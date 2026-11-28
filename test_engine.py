import unittest
from datetime import date

from finance_engine import (Invoice, Txn, check_invoice, classify_msme, emi, gstin_check_char, inr,
                            principal_for_emi, validate_gstin, validate_ifsc, validate_pan)
from finance_engine.rubric import balance_breaks

GOOD = "29ABCPK1234L1Z" + gstin_check_char("29ABCPK1234L1Z")


class IndianCodes(unittest.TestCase):
    def test_gstin_valid(self):
        r = validate_gstin(GOOD)
        self.assertTrue(r.valid, r.issues)
        self.assertEqual(r.details["state"], "Karnataka")
        self.assertEqual(r.details["holder_type"], "Individual")

    def test_gstin_typo_caught_by_check_char(self):
        typo = GOOD[:5] + ("X" if GOOD[5] != "X" else "Y") + GOOD[6:]
        self.assertFalse(validate_gstin(typo).valid)

    def test_pan_and_ifsc(self):
        self.assertTrue(validate_pan("ABCPK1234L").valid)
        self.assertFalse(validate_pan("ABCDK1234L").valid)  # D is not a holder type
        self.assertTrue(validate_ifsc("SBIN0001234").valid)
        self.assertFalse(validate_ifsc("SBIN1001234").valid)

    def test_intra_state_split(self):
        ok = Invoice("1", date(2026, 8, 1), GOOD, 10_000, 18, cgst=900, sgst=900, total=11_800, buyer_gstin=GOOD)
        self.assertEqual(check_invoice(ok), [])
        bad = Invoice("2", date(2026, 8, 1), GOOD, 10_000, 18, igst=1_800, total=11_800, buyer_gstin=GOOD)
        self.assertIn("GST_SPLIT_WRONG", [f.code for f in check_invoice(bad)])

    def test_post_reform_12_percent_is_off_slab(self):
        inv = Invoice("3", date(2026, 1, 5), GOOD, 10_000, 12, cgst=600, sgst=600, total=11_200)
        self.assertIn("GST_RATE_OFF_SLAB", [f.code for f in check_invoice(inv)])
        old = Invoice("4", date(2024, 1, 5), GOOD, 10_000, 12, cgst=600, sgst=600, total=11_200)
        self.assertNotIn("GST_RATE_OFF_SLAB", [f.code for f in check_invoice(old)])

    def test_msme_and_inr(self):
        self.assertEqual(classify_msme(1_00_00_000, 8_00_00_000), "Micro")
        self.assertEqual(classify_msme(1_00_00_000, 50_00_00_000), "Small")
        self.assertEqual(inr(1234567), "₹12,34,567")


class Maths(unittest.TestCase):
    def test_emi_round_trip(self):
        e = emi(5_00_000, 16, 36)
        self.assertAlmostEqual(e, 17_578.6, delta=1)
        self.assertAlmostEqual(principal_for_emi(e, 16, 36), 5_00_000, delta=1)

    def test_balance_break(self):
        rows = [Txn(date(2026, 8, 1), 100, "credit", "sales", balance_after=1_100),
                Txn(date(2026, 8, 2), 50, "debit", "purchase", balance_after=1_050),
                Txn(date(2026, 8, 3), 500, "credit", "sales", balance_after=1_250)]  # should be 1,550
        self.assertEqual([f.code for f in balance_breaks(rows)], ["BALANCE_BREAK"])


if __name__ == "__main__":
    unittest.main()
