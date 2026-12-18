"""A real statement arrives as a plain CSV, with no envelope and its own spelling."""
import unittest
from datetime import date, timedelta

from wapsi.detectors import detect
from wapsi.statement import BANNER, HEADER, LayoutError, parse_text

PLAIN_HEADER = ",".join(HEADER)


def plain(*rows: str) -> str:
    return "\n".join([PLAIN_HEADER, *rows]) + "\n"


def row(key="R0001", day="2026-11-02", direction="debit", rail="UPI", status="SUCCESS", amount="250000",
        ref="UPI/412345678901/RENTAL", merchant="", fee="", mandate="", link="", domestic="true",
        evidence="") -> str:
    return ",".join([key, day, direction, rail, status, amount, ref, merchant, fee, mandate, link, domestic,
                     evidence, ""])


class PlainCsvIsRead(unittest.TestCase):
    def test_a_statement_without_the_envelope_is_read(self):
        parsed = parse_text(plain(row()))
        self.assertEqual(len(parsed.rows), 1)
        self.assertEqual(parsed.coverage_start, date(2026, 11, 2))
        self.assertEqual(parsed.coverage_end, date(2026, 11, 2))

    def test_coverage_comes_from_the_rows_when_there_is_no_coverage_line(self):
        parsed = parse_text(plain(row(day="2026-11-02"), row(key="R0002", day="2026-11-09", ref="UPI/2")))
        self.assertEqual(parsed.coverage_start, date(2026, 11, 2))
        self.assertEqual(parsed.coverage_end, date(2026, 11, 9))

    def test_the_enveloped_form_still_works(self):
        text = "\n".join([BANNER, "Holder: x", "Account: y", PLAIN_HEADER,
                          "Coverage: 2026-11-01 to 2026-11-30", row(), "END OF SYNTHETIC STATEMENT"]) + "\n"
        self.assertEqual(len(parse_text(text).rows), 1)

    def test_a_statement_in_an_unknown_layout_is_refused(self):
        for bad in ("row_id,date\nR0001,2026-11-02\n", "R0001,2026-11-02,debit\n", ""):
            with self.subTest(text=bad[:20]):
                with self.assertRaises(LayoutError):
                    parse_text(bad)

    def test_true_and_false_are_read_as_domestic_flags(self):
        self.assertTrue(parse_text(plain(row(domestic="true"))).rows[0].domestic)
        self.assertFalse(parse_text(plain(row(domestic="false"))).rows[0].domestic)


class RailFromTheData(unittest.TestCase):
    def test_a_mandate_code_makes_a_upi_row_an_autopay(self):
        parsed = parse_text(plain(row(rail="UPI", merchant="HOTSTAR", mandate="HOTSTAR-M9")))
        self.assertEqual(parsed.rows[0].rail, "upi_autopay")

    def test_an_empty_merchant_is_a_transfer_and_a_brand_is_a_merchant_payment(self):
        self.assertEqual(parse_text(plain(row(merchant=""))).rows[0].rail, "upi_transfer")
        self.assertEqual(parse_text(plain(row(merchant="BIGBASKET"))).rows[0].rail, "upi_merchant")
        self.assertEqual(parse_text(plain(row(merchant="MCC5812"))).rows[0].rail, "upi_merchant")
        self.assertEqual(parse_text(plain(row(merchant="Rahul Sharma"))).rows[0].rail, "upi_transfer")


class EvidenceIsCorroboration(unittest.TestCase):
    def test_a_failed_payment_is_late_without_any_evidence_phrase(self):
        text = plain(row(rail="UPI", status="FAILED", merchant="FLIPKART INTERNET", evidence=""))
        parsed = parse_text(text)
        leads = detect(parsed, date(2026, 11, 30))
        self.assertEqual([(lead.kind, lead.row_id) for lead in leads], [("delayed_upi", "R0001")])
        self.assertEqual(leads[0].deadline, date(2026, 11, 7))

    def test_an_unrecognised_evidence_remark_is_kept_as_other(self):
        parsed = parse_text(plain(row(status="FAILED", evidence="Beneficiary bank did not respond within TAT")))
        self.assertEqual(parsed.rows[0].evidence, "other")

    def test_the_flag_date_is_read_from_the_remark(self):
        parsed = parse_text(plain(row(rail="UPI", merchant="HOTSTAR", mandate="HOTSTAR-M9",
                                      evidence="Customer flagged mandate unwanted on 06-Nov-2026")))
        self.assertEqual(parsed.rows[0].mandate_flagged_on, date(2026, 11, 6))


class AnUnwantedMandateIsWorthMoney(unittest.TestCase):
    def test_the_debit_after_the_flag_is_the_amount_owed(self):
        text = plain(row(rail="UPI", merchant="HOTSTAR", mandate="HOTSTAR-M9", amount="29900",
                         evidence="Customer flagged mandate unwanted on 06-Nov-2026"),
                     row(key="R0002", day="2026-12-06", rail="UPI", merchant="HOTSTAR", mandate="HOTSTAR-M9",
                         amount="29900", ref="UPI/2", evidence="Customer flagged mandate unwanted on 06-Nov-2026"))
        leads = detect(parse_text(text), date(2026, 12, 10))
        self.assertEqual([(lead.kind, lead.row_id, lead.open_principal_paise) for lead in leads],
                         [("unwanted_autopay", "R0002", 29900)])


if __name__ == "__main__":
    unittest.main()
