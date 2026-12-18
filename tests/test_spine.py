from dataclasses import asdict
from datetime import date, timedelta
import importlib.util
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from wapsi.__main__ import policy_from
from wapsi.detectors import detect, KINDS
from wapsi.fixtures import CUTOFF, DAY, TARIFFS, UNWANTED, fixture, generate, make_pdf
from wapsi.statement import LayoutError, load_statement, parse_text


class Spine(unittest.TestCase):
    def run_case(self, group, i=0, as_of=CUTOFF, *, tariffs=TARIFFS, unwanted=UNWANTED):
        text, labels = fixture(i, group)
        options = policy_from({"tariffs": tariffs, "unwanted": unwanted})
        return detect(parse_text(text), as_of, tariffs=options[0], unwanted=options[1]), labels

    def test_four_detectors_match_planted_rows(self):
        for group in KINDS:
            for i in range(6):
                with self.subTest(group=group, index=i):
                    result, labels = self.run_case(group, i)
                    self.assertEqual([(r.kind, r.row_id) for r in result], [(x["kind"], x["row_id"]) for x in labels])

    def test_clean_controls(self):
        self.assertEqual(self.run_case("clean")[0], [])

    def test_upi_deadline_and_calendar_boundary(self):
        self.assertEqual(self.run_case("delayed_upi", as_of=DAY + timedelta(days=1))[0], [])
        result = self.run_case("delayed_upi", as_of=DAY + timedelta(days=2))[0][0]
        self.assertEqual(result.deadline, date(2026, 11, 2))
        self.assertEqual(result.illustrative_delay_paise, 10000)
        self.assertEqual(result.open_principal_paise, 7800)
        self.assertEqual(self.run_case("delayed_upi", i=1, as_of=DAY + timedelta(days=5))[0], [])
        late = self.run_case("delayed_upi", i=1)[0][0]
        self.assertEqual(late.deadline, date(2026, 11, 6))
        self.assertEqual(late.illustrative_delay_paise, 30000)
        self.assertEqual(late.open_principal_paise, 0)

    def test_as_of_excludes_future_credits_and_caps_at_coverage(self):
        future = self.run_case("delayed_upi", i=1, as_of=DAY + timedelta(days=7))[0][0]
        self.assertEqual(future.open_principal_paise, 7800)
        self.assertEqual(future.illustrative_delay_paise, 20000)
        beyond = self.run_case("delayed_upi", as_of=DAY + timedelta(days=90))[0]
        self.assertEqual(beyond, self.run_case("delayed_upi")[0])
        self.assertEqual(self.run_case("delayed_upi", i=2)[0][0].open_principal_paise, 4800)

    def test_fee_is_not_guessed_when_tariff_ambiguous(self):
        self.assertEqual(self.run_case("fee_mismatch", tariffs=TARIFFS + TARIFFS)[0], [])
        self.assertEqual(self.run_case("fee_mismatch", tariffs=[])[0], [])

    def test_autopay_flag_does_not_claim_the_charge_is_owed(self):
        lead = self.run_case("unwanted_autopay")[0][0]
        self.assertIsNone(lead.open_principal_paise)
        self.assertIsNone(lead.illustrative_delay_paise)
        self.assertEqual(self.run_case("unwanted_autopay", unwanted={})[0], [])

    def test_raw_identity_is_not_present_downstream(self):
        text, _ = fixture(3, "duplicate_debit")
        statement = parse_text(text)
        actual = json.dumps(asdict(statement), default=str)
        for marker in ("Synthetic Person", "SYNTHETIC-000-20", "fixture-person@synthetic", "DEMO-DUP-3"):
            self.assertIn(marker, text)
            self.assertNotIn(marker, actual)
        self.assertEqual(statement.rows[1].reference, statement.rows[2].reference)

    def test_invalid_layout_fails_without_printing_value(self):
        text, _ = fixture(0, "clean")
        for bad in (text.replace("R0001", "secret-value"), text.replace("7800", "-1", 1),
                    text.replace("END OF SYNTHETIC STATEMENT", ""), "arbitrary bank statement"):
            with self.assertRaises(LayoutError) as e:
                parse_text(bad)
            self.assertNotIn("secret-value", str(e.exception))

    def test_bad_reversal_links_are_rejected(self):
        text, _ = fixture(0, "clean")
        with self.assertRaises(LayoutError):
            parse_text(text.replace("R0002,yes,", "R9999,yes,", 1))

    @unittest.skipUnless(shutil.which("pdftotext") or importlib.util.find_spec("pypdf"), "PDF extractor not installed")
    def test_local_pdf_and_text_paths_are_equivalent(self):
        text, _ = fixture(0, "delayed_upi")
        with TemporaryDirectory() as directory:
            path = Path(directory) / "demo.pdf"
            path.write_bytes(make_pdf(text))
            self.assertEqual(load_statement(path), parse_text(text))
            path.write_bytes(b"not a pdf")
            with self.assertRaises(LayoutError):
                load_statement(path)

    def test_generate_refuses_overwrite(self):
        with TemporaryDirectory() as directory:
            target = Path(directory) / "fixture"
            path = generate(target, copies=2)
            self.assertEqual(len(json.loads(path.read_text())["statements"]), 10)
            with self.assertRaises(FileExistsError):
                generate(target)
