"""The parser reads a statement the way a bank prints it, and still fails closed."""
import csv
import json
import unittest
from dataclasses import asdict
from datetime import date

from wapsi.statement import BANNER, HEADER, LayoutError, parse_text

DAY = "2026-11-01"


def statement(*rows: str, coverage: str = f"{DAY} to 2026-11-15") -> str:
    return "\n".join([BANNER, "Holder: R. Sharma", "Account: 50100234567890", ",".join(HEADER), f"Coverage: {coverage}",
                      *rows, "END OF SYNTHETIC STATEMENT"]) + "\n"


def row(key="R0001", day=DAY, direction="debit", rail="upi_transfer", status="failed", amount="7800",
        ref="S/8891", merchant="SHOP_LABS", fee="", mandate="", link="", domestic="yes",
        evidence="beneficiary_not_credited") -> str:
    return ",".join([key, day, direction, rail, status, amount, ref, merchant, fee, mandate, link, domestic,
                     evidence, "priya.s@synthetic"])


class StatusAndRail(unittest.TestCase):
    def test_status_is_accepted_in_any_case(self):
        for printed in ("FAILED", "failed", "Failed", "Unsuccessful", "DECLINED"):
            with self.subTest(printed=printed):
                parsed = parse_text(statement(row(status=printed)))
                self.assertEqual(parsed.rows[0].status, "failed")

    def test_printed_rail_names_map_to_canonical_rails(self):
        cases = {"UPI": "upi_transfer", "upi transfer": "upi_transfer", "IMPS": "other", "NEFT": "other",
                 "Bank Charges": "bank_fee"}
        for printed, canonical in cases.items():
            with self.subTest(printed=printed):
                parsed = parse_text(statement(row(rail=printed, fee="MNTFEE" if canonical == "bank_fee" else "",
                                                  merchant="SHOP_LABS" if canonical != "bank_fee" else "")))
                self.assertEqual(parsed.rows[0].rail, canonical)

    def test_a_bare_upi_rail_is_resolved_by_its_evidence(self):
        merchant = parse_text(statement(row(rail="UPI", evidence="merchant confirmation not received")))
        self.assertEqual(merchant.rows[0].rail, "upi_merchant")
        transfer = parse_text(statement(row(rail="UPI", evidence="beneficiary account not credited")))
        self.assertEqual(transfer.rows[0].rail, "upi_transfer")

    def test_a_bare_upi_failure_without_evidence_fails_closed(self):
        with self.assertRaises(LayoutError) as caught:
            parse_text(statement(row(rail="UPI", evidence="")))
        self.assertNotIn("UPI", str(caught.exception))


class EvidenceAndCodes(unittest.TestCase):
    def test_evidence_phrases_map_to_canonical_evidence(self):
        cases = {"beneficiary account not credited": "beneficiary_not_credited",
                 "Amount not credited to beneficiary": "beneficiary_not_credited",
                 "confirmation not received at merchant location": "merchant_confirmation_not_received",
                 "no confirmation from merchant": "merchant_confirmation_not_received"}
        for printed, canonical in cases.items():
            with self.subTest(printed=printed):
                self.assertEqual(parse_text(statement(row(evidence=printed))).rows[0].evidence, canonical)

    def test_an_unrecognised_evidence_phrase_fails_closed_without_echo(self):
        with self.assertRaises(LayoutError) as caught:
            parse_text(statement(row(evidence="something the parser has never seen")))
        self.assertNotIn("never seen", str(caught.exception))

    def test_fee_and_mandate_codes_do_not_need_their_fixture_prefix(self):
        parsed = parse_text(statement(row(rail="bank_fee", fee="mntfee", merchant="", evidence="")))
        self.assertEqual(parsed.rows[0].fee_code, "MNTFEE")
        autopay = parse_text(statement(row(rail="upi autopay", mandate="sub_stream", evidence="")))
        self.assertEqual(autopay.rows[0].mandate_code, "SUB_STREAM")

    def test_an_unknown_status_fails_closed(self):
        for printed in ("unknown", "settled", "reversed", "weird status"):
            with self.subTest(printed=printed):
                with self.assertRaises(LayoutError) as caught:
                    parse_text(statement(row(status=printed)))
                self.assertNotIn(printed, str(caught.exception))


class FreeTextIsAliased(unittest.TestCase):
    def test_a_merchant_name_is_aliased_not_passed_through(self):
        parsed = parse_text(statement(row(merchant="Acme Store Pvt Ltd")))
        self.assertEqual(parsed.rows[0].merchant_code, "MER-0001")
        self.assertNotIn("Acme", json.dumps(asdict(parsed), default=str))

    def test_the_same_merchant_gets_the_same_alias_and_a_new_one_gets_the_next(self):
        parsed = parse_text(statement(row(key="R0001", merchant="Acme Store"),
                                      row(key="R0002", ref="S/2", merchant="acme store"),
                                      row(key="R0003", ref="S/3", merchant="Corner Cafe")))
        self.assertEqual(parsed.rows[0].merchant_code, parsed.rows[1].merchant_code)
        self.assertNotEqual(parsed.rows[0].merchant_code, parsed.rows[2].merchant_code)

    def test_references_with_slashes_and_spaces_are_aliased(self):
        parsed = parse_text(statement(row(ref="UPI/2026/8891 A"), row(key="R0002", ref="UPI/2026/8891 A")))
        self.assertEqual(parsed.rows[0].reference, parsed.rows[1].reference)
        self.assertNotIn("8891", parsed.rows[0].reference)

    def test_a_merchant_field_that_is_not_a_name_or_a_code_fails_closed(self):
        with self.assertRaises(LayoutError):
            parse_text(statement(row(merchant="ACME\x00STORE")))

    def test_an_unreadable_byte_sequence_fails_closed_in_every_field(self):
        for field in ("merchant", "ref", "evidence", "status"):
            with self.subTest(field=field):
                with self.assertRaises(LayoutError) as caught:
                    parse_text(statement(row(**{field: "ACME\x00STORE"})))
                self.assertNotIn("ACME", str(caught.exception))

    def test_a_csv_reader_failure_becomes_a_fail_closed_rejection(self):
        from unittest.mock import patch
        with patch("wapsi.statement.csv.reader", side_effect=csv.Error("boom")):
            with self.assertRaises(LayoutError) as caught:
                parse_text(statement(row()))
        self.assertNotIn("boom", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
