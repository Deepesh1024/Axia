"""Run the CreditLens rubric on a synthetic Bengaluru kirana wholesaler, clean and tampered.

    python3 demo.py
"""
import copy
import json
import random
from datetime import date

from finance_engine import GstReturn, Invoice, LoanRequest, Txn, assess, gstin_check_char, inr


def gstin(first14: str) -> str:
    return first14 + gstin_check_char(first14)


BORROWER = gstin("29ABCPK1234L1Z")  # Karnataka, individual proprietor
LOCAL_SUPPLIER = gstin("29AAACS1234F1Z")  # Karnataka company
MUMBAI_SUPPLIER = gstin("27AAFCM5678K1Z")  # Maharashtra firm


def synthetic_statement(seed: int = 7) -> tuple[list[Txn], list[GstReturn]]:
    rng = random.Random(seed)
    customers = ["Sharma Traders", "Annapurna Hotel", "Sri Ganesh Stores", "UPI walk-in"]
    balance = 1_50_000.0
    txns, returns = [], []
    for month in range(5, 11):  # May to October 2026
        rows = []
        for _ in range(10):
            rows.append((rng.randint(2, 28), round(rng.uniform(25_000, 45_000)), "credit", "sales", rng.choice(customers)))
        for _ in range(4):
            rows.append((rng.randint(3, 27), round(rng.uniform(45_000, 55_000)), "debit", "purchase", "Suppliers"))
        rows += [(1, 25_000, "debit", "rent", "Landlord"), (7, 12_000, "debit", "loan_emi", "Bajaj Finance"),
                 (28, 30_000, "debit", "salary", "Staff")]
        rows.sort(key=lambda r: r[0])
        month_sales = 0
        for i, (day, amt, direction, cat, party) in enumerate(rows):
            balance += amt if direction == "credit" else -amt
            month_sales += amt if cat == "sales" else 0
            txns.append(Txn(date(2026, month, day), amt, direction, cat, party, round(balance, 2),
                            f"bank_{month:02d}.pdf#row{i + 1}"))
        filed = date(2026, month + 1, 20) if month != 8 else date(2026, 9, 27)  # one late filing
        returns.append(GstReturn(f"2026-{month:02d}", month_sales * 0.93, filed, date(2026, month + 1, 20)))
    return txns, returns


def invoices() -> list[Invoice]:
    return [
        Invoice("SV/2026/0412", date(2026, 8, 3), LOCAL_SUPPLIER, 40_000, 5, cgst=1_000, sgst=1_000, total=42_000,
                buyer_gstin=BORROWER, source="invoice_photo_1.jpg"),
        Invoice("MT-8891", date(2026, 9, 12), MUMBAI_SUPPLIER, 30_000, 18, igst=5_400, total=35_400,
                buyer_gstin=BORROWER, source="invoice_photo_2.jpg"),
    ]


def report(title: str, a) -> None:
    print(f"\n{'=' * 72}\n{title}\n{'=' * 72}")
    f = a.features
    print(f"Period {f['period']} · avg inflow {inr(f['avg_monthly_inflow'])}/month · "
          f"surplus {inr(f['avg_monthly_surplus'])}/month · ABB {inr(f['abb'])}")
    print(f"Existing EMI {inr(f['existing_emi'])} + proposed EMI {inr(f['proposed_emi'])}\n")
    print(f"{'Criterion':<48}{'Value':>9}{'Pts':>6}{'Wt':>5}{'Adds':>7}")
    for c in a.criteria:
        print(f"{c['label']:<48}{c['value'] or '—':>9}{c['points']:>6.0f}{c['weight']:>5.0f}{c['contribution']:>7.1f}")
    print(f"\nScore {a.score:.1f}/100 → Grade {a.grade} ({a.risk_label})")
    print(f"Max eligible loan: {inr(a.max_eligible_loan)}")
    for fl in a.flags:
        print(f"  [{fl.severity.upper()}] {fl.code}: {fl.message}  ({fl.source})")
    for k in a.knockouts:
        print(f"  KNOCK-OUT → {k}")
    print(f"Decision: {a.decision}")


if __name__ == "__main__":
    loan = LoanRequest(amount=5_00_000, annual_rate_pct=16, tenure_months=36)
    txns, returns = synthetic_statement()
    clean = assess(BORROWER, txns, invoices(), returns, loan)
    report("CLEAN DOCUMENTS", clean)

    # Tampered: inflate one sales credit without fixing balances, wrong GST split, duplicate invoice.
    bad_txns = copy.deepcopy(txns)
    target = next(t for t in bad_txns if t.category == "sales" and t.day.month == 8)
    target.amount += 90_000
    bad_invoices = invoices()
    bad_invoices[1].cgst, bad_invoices[1].sgst, bad_invoices[1].igst = 2_700, 2_700, 0  # inter-state billed as intra
    bad_invoices.append(copy.deepcopy(bad_invoices[0]))
    bad_invoices[-1].source = "invoice_photo_3.jpg"
    tampered = assess(BORROWER, bad_txns, bad_invoices, returns, loan)
    report("TAMPERED DOCUMENTS", tampered)

    print("\nJSON handed to Gemini for the memo (excerpt):")
    print(json.dumps(clean.to_dict(), indent=2, default=str)[:900], "...")
