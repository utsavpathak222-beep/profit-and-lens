"""Indian finance primitives: rupee formatting, amount in words, GSTIN, PAN, IFSC.

Everything here is plain deterministic code. Reference answers are computed from
these functions, never from a model.
"""
from __future__ import annotations

import random
import re
from decimal import ROUND_HALF_UP, Decimal

# GST state codes (first two digits of a GSTIN) -> state / UT name.
STATES = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh",
    "05": "Uttarakhand", "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh",
    "10": "Bihar", "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha",
    "22": "Chhattisgarh", "23": "Madhya Pradesh", "24": "Gujarat", "27": "Maharashtra",
    "29": "Karnataka", "30": "Goa", "32": "Kerala", "33": "Tamil Nadu", "36": "Telangana",
    "37": "Andhra Pradesh",
}

GSTIN_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def money(x) -> Decimal:
    """Round to paise."""
    return Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def format_inr(x, symbol: bool = False, decimals: bool = True) -> str:
    """12,34,567.50 style grouping (last 3 digits, then pairs)."""
    d = money(x)
    neg = d < 0
    d = abs(d)
    whole, frac = f"{d:.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    s = whole + (f".{frac}" if decimals else "")
    if symbol:
        s = "₹" + s
    return ("-" if neg else "") + s


def format_western(x) -> str:
    """1,234,567.50 style, used for distractor checks."""
    return f"{money(x):,.2f}"


_ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
         "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen",
         "Eighteen", "Nineteen"]
_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def _two(n: int) -> str:
    if n < 20:
        return _ONES[n]
    return (_TENS[n // 10] + (" " + _ONES[n % 10] if n % 10 else "")).strip()


def _three(n: int) -> str:
    h, r = divmod(n, 100)
    parts = []
    if h:
        parts.append(_ONES[h] + " Hundred")
    if r:
        parts.append(_two(r))
    return " ".join(parts)


def int_in_words(n: int) -> str:
    """Indian system: crore, lakh, thousand, hundred."""
    if n == 0:
        return "Zero"
    parts = []
    crore, n = divmod(n, 10_000_000)
    lakh, n = divmod(n, 100_000)
    thousand, n = divmod(n, 1000)
    if crore:
        parts.append(int_in_words(crore) + " Crore")
    if lakh:
        parts.append(_two(lakh) + " Lakh")
    if thousand:
        parts.append(_two(thousand) + " Thousand")
    if n:
        parts.append(_three(n))
    return " ".join(parts)


def amount_in_words(x) -> str:
    d = money(x)
    rupees = int(d)
    paise = int((d - rupees) * 100)
    s = "Rupees " + int_in_words(rupees)
    if paise:
        s += " and " + _two(paise) + " Paise"
    return s + " Only"


# ---------------------------------------------------------------- identifiers

def gstin_checksum(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14):
        v = GSTIN_CHARS.index(ch) * (1 if i % 2 == 0 else 2)
        total += v // 36 + v % 36
    return GSTIN_CHARS[(36 - total % 36) % 36]


def gstin_valid(g: str) -> bool:
    g = g.strip().upper()
    if not re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]", g):
        return False
    return g[:2] in STATES and gstin_checksum(g[:14]) == g[14]


def make_pan(rng: random.Random, entity: str = "C") -> str:
    L = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    return ("".join(rng.choice(L) for _ in range(3)) + entity + rng.choice(L)
            + f"{rng.randint(0, 9999):04d}" + rng.choice(L))


def make_gstin(rng: random.Random, state: str | None = None, entity: str = "C") -> str:
    state = state or rng.choice(sorted(STATES))
    first14 = state + make_pan(rng, entity) + rng.choice("123") + "Z"
    return first14 + gstin_checksum(first14)


def make_ifsc(rng: random.Random, bank: str) -> str:
    return bank + "0" + f"{rng.randint(0, 999999):06d}"


# HSN/SAC codes with their usual GST rate (illustrative goods and services).
HSN = [
    ("8471", "Laptop computer", 18), ("8443", "Laser printer", 18), ("9403", "Office chair", 18),
    ("4820", "Ruled notebooks", 12), ("4901", "Printed books", 0), ("8517", "Mobile phone", 18),
    ("3004", "Medicines (packaged)", 12), ("0402", "Milk powder", 5), ("1006", "Basmati rice", 5),
    ("6109", "Cotton T-shirts", 5), ("8528", "LED monitor", 18), ("8504", "UPS 1 kVA", 18),
    ("3305", "Shampoo", 18), ("2201", "Packaged water", 18), ("9983", "IT consulting services", 18),
    ("9954", "Civil works contract", 18), ("8414", "Ceiling fan", 18), ("7323", "Steel utensils", 12),
    ("2106", "Namkeen snacks", 12), ("8708", "Car brake pads", 28), ("8703", "Two-wheeler spare kit", 28),
]
