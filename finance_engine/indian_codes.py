"""Indian identifiers, GST arithmetic and MSME classification.

Everything here is deterministic: no model calls. Rates and thresholds that change
with the law live in the tables at the top so they can be updated without touching
the logic. Verify them against current CBIC / Ministry notifications before use.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

# --------------------------------------------------------------------------------------
# Reference tables (update when the law changes)
# --------------------------------------------------------------------------------------

GST_STATE_CODES = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh",
    "05": "Uttarakhand", "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh",
    "10": "Bihar", "11": "Sikkim", "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur",
    "15": "Mizoram", "16": "Tripura", "17": "Meghalaya", "18": "Assam", "19": "West Bengal",
    "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh",
    "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra",
    "29": "Karnataka", "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu",
    "34": "Puducherry", "35": "Andaman and Nicobar Islands", "36": "Telangana",
    "37": "Andhra Pradesh", "38": "Ladakh", "97": "Other Territory", "99": "Centre Jurisdiction",
}

# 4th character of a PAN gives the holder type.
PAN_HOLDER_TYPES = {
    "P": "Individual", "C": "Company", "H": "Hindu Undivided Family", "F": "Firm / LLP",
    "A": "Association of Persons", "T": "Trust", "B": "Body of Individuals",
    "L": "Local Authority", "J": "Artificial Juridical Person", "G": "Government",
}

# GST rate slabs in force from a given date (percent). The September 2025 rationalisation
# moved most goods to 5% / 18% with a 40% rate for luxury and sin goods; 28% is kept for
# items still on it during transition. An off-slab rate is a WARNING, not proof of fraud.
GST_SLABS_FROM = [
    (date(2017, 7, 1), {0, 0.25, 1.5, 3, 5, 12, 18, 28}),
    (date(2025, 9, 22), {0, 0.25, 1.5, 3, 5, 18, 28, 40}),
]

# B2B e-invoicing (IRN) is mandatory above this aggregate annual turnover.
E_INVOICE_AATO_THRESHOLD = 5_00_00_000  # ₹5 crore

# MSME (Udyam) classification: (max plant & machinery investment, max turnover), revised 2025.
MSME_LIMITS = [
    ("Micro", 2_50_00_000, 10_00_00_000),
    ("Small", 25_00_00_000, 100_00_00_000),
    ("Medium", 125_00_00_000, 500_00_00_000),
]

ROUNDING_TOLERANCE = 1.0  # rupees allowed for rounding on tax lines

# --------------------------------------------------------------------------------------
# Results
# --------------------------------------------------------------------------------------


@dataclass
class Flag:
    code: str
    severity: str  # "critical" | "warning" | "info"
    message: str
    source: str = ""

    def to_dict(self) -> dict:
        return {"code": self.code, "severity": self.severity, "message": self.message, "source": self.source}


@dataclass
class IdCheck:
    value: str
    valid: bool
    details: dict = field(default_factory=dict)
    issues: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------------------
# Identifiers
# --------------------------------------------------------------------------------------

_PAN_RE = re.compile(r"^[A-Z]{3}[" + "".join(PAN_HOLDER_TYPES) + r"][A-Z]\d{4}[A-Z]$")
_IFSC_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
_GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_GSTIN_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def gstin_check_char(first14: str) -> str:
    """Check character (15th) of a GSTIN, using the published mod-36 algorithm."""
    total = 0
    for i, ch in enumerate(first14):
        product = _GSTIN_CHARS.index(ch) * (2 if i % 2 else 1)
        total += product // 36 + product % 36
    return _GSTIN_CHARS[(36 - total % 36) % 36]


def validate_pan(pan: str) -> IdCheck:
    pan = pan.strip().upper()
    if not _PAN_RE.match(pan):
        return IdCheck(pan, False, issues=["PAN must be 5 letters, 4 digits, 1 letter with a valid holder type"])
    return IdCheck(pan, True, {"holder_type": PAN_HOLDER_TYPES[pan[3]]})


def validate_ifsc(ifsc: str) -> IdCheck:
    ifsc = ifsc.strip().upper()
    if not _IFSC_RE.match(ifsc):
        return IdCheck(ifsc, False, issues=["IFSC must be 4 letters, a 0, then 6 letters or digits"])
    return IdCheck(ifsc, True, {"bank_code": ifsc[:4], "branch_code": ifsc[5:]})


def validate_gstin(gstin: str) -> IdCheck:
    gstin = gstin.strip().upper()
    if not _GSTIN_RE.match(gstin):
        return IdCheck(gstin, False, issues=["GSTIN does not match the 15-character format"])
    issues = []
    state = GST_STATE_CODES.get(gstin[:2])
    if state is None:
        issues.append(f"Unknown state code {gstin[:2]}")
    pan_check = validate_pan(gstin[2:12])
    if not pan_check.valid:
        issues.append("Embedded PAN is not valid")
    expected = gstin_check_char(gstin[:14])
    if gstin[14] != expected:
        issues.append(f"Check character is {gstin[14]}, expected {expected}: likely typo or fabricated")
    return IdCheck(
        gstin,
        not issues,
        {"state_code": gstin[:2], "state": state, "pan": gstin[2:12],
         "holder_type": pan_check.details.get("holder_type"), "registration_no": gstin[12]},
        issues,
    )


# --------------------------------------------------------------------------------------
# GST invoice arithmetic
# --------------------------------------------------------------------------------------


@dataclass
class Invoice:
    number: str
    invoice_date: date
    supplier_gstin: str
    taxable_value: float
    gst_rate: float  # percent
    cgst: float = 0.0
    sgst: float = 0.0
    igst: float = 0.0
    cess: float = 0.0
    total: float | None = None
    buyer_gstin: str | None = None
    place_of_supply: str | None = None  # 2-digit state code; defaults to buyer's state
    irn: str | None = None  # e-invoice reference number
    supplier_aato: float | None = None  # supplier's aggregate annual turnover, if known
    source: str = ""


def slabs_on(day: date) -> set[float]:
    current = GST_SLABS_FROM[0][1]
    for start, slabs in GST_SLABS_FROM:
        if day >= start:
            current = slabs
    return current


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= ROUNDING_TOLERANCE


def check_invoice(inv: Invoice) -> list[Flag]:
    """Deterministic GST checks on one invoice. Returns flags; empty means it passed."""
    flags: list[Flag] = []
    src = inv.source or inv.number

    supplier = validate_gstin(inv.supplier_gstin)
    if not supplier.valid:
        flags.append(Flag("GSTIN_INVALID", "critical", f"Supplier GSTIN {inv.supplier_gstin}: {'; '.join(supplier.issues)}", src))
        return flags  # nothing else can be trusted

    if inv.gst_rate not in slabs_on(inv.invoice_date):
        flags.append(Flag("GST_RATE_OFF_SLAB", "warning",
                          f"Rate {inv.gst_rate}% is not a GST slab on {inv.invoice_date:%d %b %Y}", src))

    expected_tax = inv.taxable_value * inv.gst_rate / 100
    pos = inv.place_of_supply or (inv.buyer_gstin[:2] if inv.buyer_gstin else inv.supplier_gstin[:2])
    intra_state = pos == inv.supplier_gstin[:2]

    if intra_state:
        if not (_close(inv.cgst, expected_tax / 2) and _close(inv.sgst, expected_tax / 2)) or inv.igst > ROUNDING_TOLERANCE:
            flags.append(Flag("GST_SPLIT_WRONG", "critical",
                              f"Intra-state supply: expected CGST = SGST = ₹{expected_tax / 2:,.2f} and no IGST; "
                              f"invoice shows CGST ₹{inv.cgst:,.2f}, SGST ₹{inv.sgst:,.2f}, IGST ₹{inv.igst:,.2f}", src))
    else:
        if not _close(inv.igst, expected_tax) or inv.cgst > ROUNDING_TOLERANCE or inv.sgst > ROUNDING_TOLERANCE:
            flags.append(Flag("GST_SPLIT_WRONG", "critical",
                              f"Inter-state supply: expected IGST ₹{expected_tax:,.2f} only; invoice shows "
                              f"CGST ₹{inv.cgst:,.2f}, SGST ₹{inv.sgst:,.2f}, IGST ₹{inv.igst:,.2f}", src))

    if inv.total is not None:
        expected_total = inv.taxable_value + inv.cgst + inv.sgst + inv.igst + inv.cess
        if not _close(inv.total, expected_total):
            flags.append(Flag("INVOICE_TOTAL_MISMATCH", "critical",
                              f"Total ₹{inv.total:,.2f} ≠ taxable + taxes ₹{expected_total:,.2f}", src))

    if inv.buyer_gstin and inv.supplier_aato and inv.supplier_aato > E_INVOICE_AATO_THRESHOLD and not inv.irn:
        flags.append(Flag("E_INVOICE_MISSING", "warning",
                          "B2B invoice from a supplier above the e-invoicing threshold has no IRN", src))
    return flags


def duplicate_invoices(invoices: list[Invoice]) -> list[Flag]:
    seen: dict[tuple[str, str], Invoice] = {}
    flags = []
    for inv in invoices:
        key = (inv.supplier_gstin.upper(), inv.number.strip().upper())
        if key in seen:
            flags.append(Flag("DUPLICATE_INVOICE", "critical",
                              f"Invoice {inv.number} from {inv.supplier_gstin} appears more than once",
                              f"{seen[key].source} & {inv.source}"))
        else:
            seen[key] = inv
    return flags


# --------------------------------------------------------------------------------------
# MSME classification
# --------------------------------------------------------------------------------------


def classify_msme(investment: float, turnover: float) -> str:
    """Udyam category: an enterprise must be within BOTH limits for a class."""
    for name, max_inv, max_turnover in MSME_LIMITS:
        if investment <= max_inv and turnover <= max_turnover:
            return name
    return "Large (not MSME)"


def inr(amount: float) -> str:
    """Format rupees with Indian digit grouping: 1234567 -> ₹12,34,567."""
    sign = "-" if amount < 0 else ""
    whole = f"{abs(round(amount)):d}"
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups) + "," + tail
    return f"{sign}₹{whole}"
