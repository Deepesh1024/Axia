"""CreditLens rubric engine: features -> banded points -> weighted score -> grade and loan limit.

The model (Gemini) only extracts transactions and writes the memo. Every number that
drives the decision is computed here, so the same input always gives the same result.
All thresholds and weights are STARTING VALUES: calibrate them with a lender's policy.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from statistics import mean, pstdev

from .indian_codes import Flag, Invoice, check_invoice, duplicate_invoices, inr, validate_gstin

# --------------------------------------------------------------------------------------
# Inputs
# --------------------------------------------------------------------------------------

INFLOW_EXCLUDED = {"self_transfer", "loan_disbursal"}  # money in that is not business income
OPERATING_OUT = {"purchase", "expense", "salary", "rent", "tax", "other"}


@dataclass
class Txn:
    day: date
    amount: float  # always positive
    direction: str  # "credit" | "debit"
    category: str  # sales | purchase | expense | salary | rent | tax | loan_emi | bounce | self_transfer | loan_disbursal | other
    counterparty: str = ""
    balance_after: float | None = None
    source: str = ""  # e.g. "bank_aug.pdf#p2,row14"


@dataclass
class GstReturn:
    """One GSTR-3B period."""
    period: str  # "YYYY-MM"
    outward_value: float  # taxable value + tax of outward supplies
    filed_on: date
    due_on: date


@dataclass
class LoanRequest:
    amount: float
    annual_rate_pct: float
    tenure_months: int


@dataclass
class Policy:
    min_dscr: float = 1.25  # surplus must cover all EMIs this many times
    min_abb_to_emi: float = 1.5  # average bank balance must cover EMIs this many times
    min_months: int = 6  # months of statement needed
    abb_days: tuple[int, ...] = (5, 10, 15, 20, 25)  # dates Indian lenders sample for ABB


# --------------------------------------------------------------------------------------
# Statement integrity (deterministic tamper checks)
# --------------------------------------------------------------------------------------


def balance_breaks(txns: list[Txn]) -> list[Flag]:
    """previous balance ± amount must equal the printed balance. A break means rows were edited or removed."""
    flags = []
    prev = None
    for t in txns:
        if t.balance_after is None:
            continue
        if prev is not None:
            expected = prev.balance_after + (t.amount if t.direction == "credit" else -t.amount)
            if abs(expected - t.balance_after) > 1.0:
                flags.append(Flag("BALANCE_BREAK", "critical",
                                  f"{t.day:%d %b}: balance {inr(t.balance_after)} but previous balance ± amount gives {inr(expected)}",
                                  t.source))
        prev = t
    return flags


# --------------------------------------------------------------------------------------
# Features
# --------------------------------------------------------------------------------------


def emi(principal: float, annual_rate_pct: float, months: int) -> float:
    """Standard reducing-balance EMI: P·r·(1+r)^n / ((1+r)^n − 1)."""
    r = annual_rate_pct / 12 / 100
    if r == 0:
        return principal / months
    f = (1 + r) ** months
    return principal * r * f / (f - 1)


def principal_for_emi(emi_amount: float, annual_rate_pct: float, months: int) -> float:
    """Inverse of emi(): the largest loan a given EMI can service."""
    r = annual_rate_pct / 12 / 100
    if r == 0:
        return emi_amount * months
    return emi_amount * (1 - (1 + r) ** -months) / r


def _month(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def compute_features(txns: list[Txn], gst_returns: list[GstReturn], loan: LoanRequest, policy: Policy) -> dict:
    txns = sorted(txns, key=lambda t: t.day)
    months = sorted({_month(t.day) for t in txns})
    inflow, operating, emis = defaultdict(float), defaultdict(float), defaultdict(float)
    sales_by_party: dict[str, float] = defaultdict(float)
    bounces = 0
    for t in txns:
        m = _month(t.day)
        if t.direction == "credit" and t.category not in INFLOW_EXCLUDED:
            inflow[m] += t.amount
            if t.category == "sales":
                sales_by_party[t.counterparty or "unknown"] += t.amount
        elif t.direction == "debit" and t.category in OPERATING_OUT:
            operating[m] += t.amount
        elif t.direction == "debit" and t.category == "loan_emi":
            emis[m] += t.amount
        if t.category == "bounce":
            bounces += 1

    monthly_inflow = [inflow[m] for m in months]
    monthly_surplus = [inflow[m] - operating[m] for m in months]
    avg_inflow = mean(monthly_inflow) if months else 0.0
    avg_surplus = mean(monthly_surplus) if months else 0.0
    existing_emi = mean(emis[m] for m in months) if months else 0.0
    proposed_emi = emi(loan.amount, loan.annual_rate_pct, loan.tenure_months)
    total_emi = existing_emi + proposed_emi

    # Average bank balance (ABB): balance on fixed days of each month.
    samples = []
    for m in months:
        y, mo = map(int, m.split("-"))
        for d in policy.abb_days:
            day = date(y, mo, d)
            known = [t.balance_after for t in txns if t.day <= day and t.balance_after is not None]
            if known:
                samples.append(known[-1])
    abb = mean(samples) if samples else 0.0

    gst_in_window = [r for r in gst_returns if r.period in months]
    gst_total = sum(r.outward_value for r in gst_in_window)
    bank_total = sum(inflow[m] for m in {r.period for r in gst_in_window})
    gst_ratio = gst_total / bank_total if bank_total else None

    total_sales = sum(sales_by_party.values())
    return {
        "months": len(months),
        "period": f"{months[0]} to {months[-1]}" if months else "",
        "monthly_inflow": dict(zip(months, monthly_inflow)),
        "avg_monthly_inflow": avg_inflow,
        "avg_monthly_surplus": avg_surplus,
        "inflow_cv": (pstdev(monthly_inflow) / avg_inflow) if avg_inflow else None,
        "existing_emi": existing_emi,
        "proposed_emi": proposed_emi,
        "dscr": (avg_surplus / total_emi) if total_emi else None,
        "abb": abb,
        "abb_to_emi": (abb / total_emi) if total_emi else None,
        "gst_to_bank_ratio": gst_ratio,
        "gst_bank_gap": abs(1 - gst_ratio) if gst_ratio is not None else None,
        "gst_on_time_ratio": (sum(r.filed_on <= r.due_on for r in gst_in_window) / len(gst_in_window)) if gst_in_window else None,
        "bounces_per_6m": bounces * 6 / len(months) if months else 0,
        "top_customer_share": (max(sales_by_party.values()) / total_sales) if total_sales else None,
    }


# --------------------------------------------------------------------------------------
# Rubric
# --------------------------------------------------------------------------------------


@dataclass
class Criterion:
    key: str
    label: str
    weight: float
    higher_is_better: bool
    bands: list[tuple[float, float]]  # (threshold, points); first match wins
    fmt: str = "{:.2f}"

    def points(self, value: float | None) -> float:
        if value is None:
            return 0.0
        for threshold, pts in self.bands:
            if (value >= threshold) if self.higher_is_better else (value <= threshold):
                return pts
        return 0.0


RUBRIC = [
    Criterion("dscr", "Debt service coverage (surplus ÷ all EMIs)", 25, True,
              [(2.0, 100), (1.5, 80), (1.25, 60), (1.0, 30)], "{:.2f}×"),
    Criterion("abb_to_emi", "Average bank balance ÷ all EMIs", 15, True,
              [(3.0, 100), (2.0, 80), (1.5, 60), (1.0, 30)], "{:.2f}×"),
    Criterion("inflow_cv", "Income stability (coefficient of variation)", 15, False,
              [(0.15, 100), (0.25, 80), (0.40, 50), (0.60, 20)], "{:.0%}"),
    Criterion("gst_bank_gap", "GST turnover vs bank receipts gap", 15, False,
              [(0.10, 100), (0.20, 75), (0.35, 40), (0.50, 15)], "{:.0%}"),
    Criterion("gst_on_time_ratio", "GSTR-3B filed on time", 10, True,
              [(1.0, 100), (0.9, 80), (0.75, 50), (0.5, 20)], "{:.0%}"),
    Criterion("bounces_per_6m", "Bounced payments per 6 months", 10, False,
              [(0, 100), (1, 70), (3, 30)], "{:.1f}"),
    Criterion("top_customer_share", "Largest customer's share of sales", 5, False,
              [(0.20, 100), (0.35, 70), (0.50, 40), (0.70, 15)], "{:.0%}"),
    Criterion("warning_flags", "Data-integrity warnings", 5, False,
              [(0, 100), (1, 70), (3, 30)], "{:.0f}"),
]

GRADES = [(80, "A", "Low risk"), (65, "B", "Moderate risk"), (50, "C", "Elevated risk"), (35, "D", "High risk"), (0, "E", "Very high risk")]


@dataclass
class Assessment:
    features: dict
    criteria: list[dict]
    score: float
    grade: str
    risk_label: str
    knockouts: list[str]
    flags: list[Flag]
    max_eligible_loan: float
    decision: str
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        """Facts for the memo-writing model. It may explain these, never change them."""
        return {
            "decision": self.decision, "grade": self.grade, "risk_label": self.risk_label,
            "score": round(self.score, 1), "max_eligible_loan": round(self.max_eligible_loan),
            "knockouts": self.knockouts, "criteria": self.criteria,
            "flags": [f.to_dict() for f in self.flags],
            "features": {k: v for k, v in self.features.items() if k != "monthly_inflow"},
            **self.extra,
        }


def assess(borrower_gstin: str, txns: list[Txn], invoices: list[Invoice], gst_returns: list[GstReturn],
           loan: LoanRequest, policy: Policy | None = None) -> Assessment:
    policy = policy or Policy()

    flags: list[Flag] = []
    gst_id = validate_gstin(borrower_gstin)
    if not gst_id.valid:
        flags.append(Flag("BORROWER_GSTIN_INVALID", "critical", "; ".join(gst_id.issues)))
    flags += balance_breaks(sorted(txns, key=lambda t: t.day))
    for inv in invoices:
        flags += check_invoice(inv)
    flags += duplicate_invoices(invoices)

    f = compute_features(txns, gst_returns, loan, policy)
    f["warning_flags"] = sum(fl.severity == "warning" for fl in flags)

    criteria, weighted, total_w = [], 0.0, 0.0
    for c in RUBRIC:
        value = f.get(c.key)
        pts = c.points(value)
        weighted += pts * c.weight
        total_w += c.weight
        criteria.append({"key": c.key, "label": c.label, "value": None if value is None else c.fmt.format(value),
                         "points": pts, "weight": c.weight, "contribution": round(pts * c.weight / 100, 1)})
    score = weighted / total_w

    knockouts = [f"{fl.code}: {fl.message}" for fl in flags if fl.severity == "critical"]
    if f["months"] < policy.min_months:
        knockouts.append(f"Only {f['months']} months of statements; policy needs {policy.min_months}")
    if f["dscr"] is not None and f["dscr"] < 1.0:
        knockouts.append(f"Surplus does not cover EMIs (DSCR {f['dscr']:.2f}×)")

    grade, label = next((g, l) for cut, g, l in GRADES if score >= cut)

    # Largest EMI the business can carry under both policy limits, minus what it already pays.
    emi_room = min(f["avg_monthly_surplus"] / policy.min_dscr, f["abb"] / policy.min_abb_to_emi) - f["existing_emi"]
    max_loan = max(0.0, principal_for_emi(emi_room, loan.annual_rate_pct, loan.tenure_months)) if emi_room > 0 else 0.0

    if knockouts:
        decision = "Refer to credit officer: knock-out rule triggered"
    elif grade in ("A", "B") and loan.amount <= max_loan:
        decision = "Eligible as requested"
    elif grade in ("A", "B", "C") and max_loan > 0:
        decision = f"Eligible for a reduced amount up to {inr(max_loan)}"
    else:
        decision = "Not eligible under current policy"

    return Assessment(f, criteria, score, grade, label, knockouts, flags, max_loan, decision,
                      {"borrower": gst_id.details})
