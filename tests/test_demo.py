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
        self.assertIn("planted issues found: 25 of 25", self.output)
        self.assertIn("alerts on clean statements: 0 across 6", self.output)
        self.assertIn("identifiers absent from output: 136 of 136", self.output)

    def test_it_reports_money_in_rupees(self):
        self.assertIn("money found: 1216.77", self.output)
        self.assertIn("compensation unpaid: 10200.00", self.output)
        self.assertIn("open cases: 25", self.output)

    def test_it_walks_one_case_with_its_timeline(self):
        self.assertIn("one case, end to end:", self.output)
        self.assertIn("RBI reversal deadline in fixture", self.output)
        # The walk-through stays on a case where money came back, so adding a fixture elsewhere
        # cannot change which case the demo prints.
        self.assertIn("Linked reversal posted", self.output)

    def test_it_says_which_claims_are_not_late_yet(self):
        self.assertIn("payments inside their deadline, no reversal yet:", self.output)


if __name__ == "__main__":
    unittest.main()


class DemoShowsTheAgent(unittest.TestCase):
    """The demo is the first thing anyone runs, and it printed no agent at all.

    Every claim the repo makes about being agentic lives in the dashboard and the eval. A reader
    who runs the CLI saw a detector and a timeline, so these pin the agent's next step and the
    letter it would file into that output.
    """

    def setUp(self):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            demo()
        self.output = buffer.getvalue()

    def test_it_says_what_the_agent_does_next_on_the_case_it_walked(self):
        self.assertIn("the agent on that case:", self.output)
        self.assertIn("waiting until", self.output)
        self.assertIn("files on", self.output)

    def test_the_letter_it_would_file_is_in_the_output(self):
        self.assertIn("DRAFT, not sent", self.output)
        self.assertIn("Rule relied on", self.output)

    def test_it_says_why_the_letter_s_figures_are_larger_than_the_case_s(self):
        """The demo prints 1,100.00 of compensation and a letter claiming 3,000.00. Two dates."""
        self.assertIn("cutoff; the letter", self.output)
        self.assertIn("are larger", self.output)

    def test_the_action_matches_the_export_rather_than_a_second_opinion(self):
        from wapsi.evaluate import evaluate
        from wapsi.fixtures import generate
        from tempfile import TemporaryDirectory
        from pathlib import Path

        with TemporaryDirectory() as directory:
            manifest = generate(Path(directory) / "fixtures")
            _metrics, view = evaluate(Path(directory) / "fixtures")
        recovered = [case for case in view["cases"]
                     if any("reversal posted" in event["label"].lower() for event in case["timeline"])]
        first = max(recovered or view["cases"],
                    key=lambda case: (case["illustrative_delay_paise"], case["found_paise"], case["id"]))
        assert first["agent"]["action"] in {"wait", "escalate"}
        self.assertIn(first["id"], self.output)
        self.assertIn("waiting until" if first["agent"]["action"] == "wait" else "files now",
                      self.output)


class WalkthroughMatchesTheCode(unittest.TestCase):
    """DEMO.md pastes the demo's output for a reader to compare against.

    It had drifted a whole fixture behind: the file said 30 statements and 4,600.00 of
    compensation after the code printed 31 and 10,200.00. These pin the lines a reader would
    notice, so the walkthrough cannot move without the document moving with it.
    """

    def test_the_pasted_output_is_what_the_demo_prints(self):
        from pathlib import Path

        buffer = io.StringIO()
        with redirect_stdout(buffer):
            demo()
        printed = buffer.getvalue()
        pasted = (Path(__file__).resolve().parents[1] / "DEMO.md").read_text()
        for line in printed.splitlines():
            if not line.strip():
                continue
            self.assertIn(line.rstrip(), pasted, f"DEMO.md does not paste this line: {line!r}")
