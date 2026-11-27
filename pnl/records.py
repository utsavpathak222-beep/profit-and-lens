"""Seeded record generators, one per image family.

A record is the single source of truth for a document. The renderer draws only
what is in `record["printed"]`, and every reference answer is computed from the
record by code. Some documents carry one deliberate error (an "anomaly"), stored
with its exact location so audit questions have a known answer.
"""
from __future__ import annotations

import random
from datetime import date, timedelta
from decimal import Decimal

from .indian import (HSN, STATES, amount_in_words, make_gstin, make_ifsc, money)

FIRST = ["Aarav", "Vivaan", "Ananya", "Diya", "Ishaan", "Kavya", "Rohan", "Meera", "Arjun", "Sneha",
         "Kabir", "Pooja", "Nikhil", "Riya", "Siddharth", "Neha", "Harsh", "Tanvi", "Yash", "Aditi"]
LAST = ["Sharma", "Patel", "Iyer", "Reddy", "Gupta", "Nair", "Mehta", "Joshi", "Das", "Khan",
        "Kulkarni", "Banerjee", "Singh", "Rao", "Agarwal", "Pillai", "Chauhan", "Bose", "Shah", "Menon"]
CO_A = ["Shree", "Navkar", "Sai", "Balaji", "Om", "Ganesh", "Laxmi", "Krishna", "Sunrise", "Trident",
        "Bharat", "Apex", "Vedant", "Sahyadri", "Kaveri", "Narmada", "Indus", "Orbit", "Pioneer", "Zenith"]
CO_B = ["Traders", "Enterprises", "Industries", "Distributors", "Agencies", "Tech Solutions",
        "Pharma", "Foods", "Electricals", "Steel Works", "Textiles", "Infra Projects"]
CO_SUFFIX = ["Pvt Ltd", "LLP", "", "& Co.", "Limited"]
CITIES = {"27": ["Mumbai", "Pune", "Nagpur"], "24": ["Ahmedabad", "Surat", "Vadodara"],
          "29": ["Bengaluru", "Mysuru"], "07": ["New Delhi"], "33": ["Chennai", "Coimbatore"],
          "36": ["Hyderabad"], "09": ["Lucknow", "Noida", "Kanpur"], "08": ["Jaipur", "Udaipur"],
          "19": ["Kolkata"], "23": ["Indore", "Bhopal"], "32": ["Kochi"], "06": ["Gurugram"],
          "03": ["Ludhiana"], "21": ["Bhubaneswar"], "10": ["Patna"]}
BANKS = [("HDFC", "HDFC Bank"), ("ICIC", "ICICI Bank"), ("SBIN", "State Bank of India"),
         ("UTIB", "Axis Bank"), ("KKBK", "Kotak Mahindra Bank"), ("PUNB", "Punjab National Bank"),
         ("BARB", "Bank of Baroda"), ("IDIB", "Indian Bank")]
MERCHANTS = ["SWIGGY", "ZOMATO", "AMAZON PAY", "FLIPKART", "BIGBASKET", "IRCTC", "UBER", "OLA",
             "BLINKIT", "ZEPTO", "MYNTRA", "BOOKMYSHOW", "JIO RECHARGE", "AIRTEL", "MSEDCL BILL",
             "PHONEPE MERCHANT", "DMART", "RELIANCE SMART", "APOLLO PHARMACY", "BHARAT PETROLEUM"]


def person(rng):
    return f"{rng.choice(FIRST)} {rng.choice(LAST)}"


def company(rng):
    return " ".join(x for x in [rng.choice(CO_A), rng.choice(CO_B), rng.choice(CO_SUFFIX)] if x)


def address(rng, state):
    city = rng.choice(CITIES.get(state, ["Main City"]))
    return (f"{rng.randint(1, 450)}, {rng.choice(['MG Road', 'Station Road', 'Industrial Estate', 'Ring Road', 'Market Yard', 'GIDC Phase II', 'Sector 18'])}, "
            f"{city}, {STATES[state]} - {rng.randint(110001, 799999)}")


def fy_label(d: date) -> str:
    y = d.year if d.month >= 4 else d.year - 1
    return f"{y}-{str(y + 1)[2:]}"


def rand_date(rng, start=date(2026, 4, 1), days=230):
    return start + timedelta(days=rng.randint(0, days))


# ------------------------------------------------------------------ helpers

def transpose(x: Decimal, rng: random.Random) -> Decimal:
    """Swap two adjacent, different digits of the rupee part: 15,53,488 -> 15,35,488."""
    digits = list(str(int(x)))
    spots = [i for i in range(len(digits) - 1) if digits[i] != digits[i + 1]]
    if not spots:
        return money(x + 9)
    i = rng.choice(spots)
    digits[i], digits[i + 1] = digits[i + 1], digits[i]
    return money(Decimal("".join(digits)) + (x - int(x)))


# ------------------------------------------------------------------ invoice

INVOICE_ANOMALIES = ["words_mismatch", "tax_type_wrong", "total_mismatch", "line_math", "gstin_state"]


def invoice(rng: random.Random, anomaly: str | None = None, hard: bool = False) -> dict:
    states = [s for s in STATES if s in CITIES]
    s_state = rng.choice(states)
    intra = rng.random() < 0.5
    b_state = s_state if intra else rng.choice([s for s in states if s != s_state])
    supplier = {"name": company(rng), "state": s_state, "gstin": make_gstin(rng, s_state),
                "address": address(rng, s_state)}
    buyer = {"name": company(rng), "state": b_state, "gstin": make_gstin(rng, b_state),
             "address": address(rng, b_state)}
    d = rand_date(rng)
    n_items = rng.randint(10, 15) if hard else rng.randint(2, 7)
    items = []
    for i, (hsn, desc, gst) in enumerate(rng.sample(HSN, n_items), 1):
        qty = rng.choice([1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 24, 25, 50, 100])
        rate = money(rng.choice([45, 99, 120, 250, 349.5, 499, 799, 1250, 2499, 4999, 8750, 15500, 42999, 67500]))
        taxable = money(qty * rate)
        items.append({"sno": i, "desc": desc, "hsn": hsn, "qty": qty, "rate": rate,
                      "taxable": taxable, "gst_rate": gst})
    p = {"items": [dict(it) for it in items]}
    for it in p["items"]:
        tax = money(it["taxable"] * Decimal(it["gst_rate"]) / 100)
        if intra:
            half = money(tax / 2)
            it.update(cgst=half, sgst=half, igst=Decimal("0.00"))
        else:
            it.update(cgst=Decimal("0.00"), sgst=Decimal("0.00"), igst=tax)
    rec = {"family": "invoice", "intra_state": intra, "supplier": supplier, "buyer": buyer,
           "invoice_no": f"{rng.choice(['INV', 'GST', 'TI', 'SI'])}/{fy_label(d)}/{rng.randint(1, 4999):04d}",
           "date": d, "place_of_supply": f"{STATES[b_state]} ({b_state})",
           "anomaly": None}

    def totals(items_):
        t = {k: money(sum(it[k] for it in items_)) for k in ["taxable", "cgst", "sgst", "igst"]}
        exact = t["taxable"] + t["cgst"] + t["sgst"] + t["igst"]
        grand = exact.quantize(Decimal("1"))
        t.update(round_off=money(grand - exact), grand=money(grand))
        return t

    p.update(totals(p["items"]))
    p["words"] = amount_in_words(p["grand"])
    rec["true"] = {"grand": p["grand"], "intra": intra}

    if anomaly == "words_mismatch":
        delta = rng.choice([1000, 10000, 100000, 900, 90000]) * rng.choice([1, -1])
        wrong = transpose(p["grand"], rng) if hard else max(money(p["grand"] + delta), money(1))
        p["words"] = amount_in_words(wrong)
        rec["anomaly"] = {"type": anomaly, "words_value": wrong}
    elif anomaly == "tax_type_wrong":
        for it in p["items"]:
            tax = it["cgst"] + it["sgst"] + it["igst"]
            if intra:
                it.update(cgst=Decimal("0.00"), sgst=Decimal("0.00"), igst=money(tax))
            else:
                half = money(tax / 2)
                it.update(cgst=half, sgst=half, igst=Decimal("0.00"))
        p.update(totals(p["items"]))
        p["words"] = amount_in_words(p["grand"])
        rec["anomaly"] = {"type": anomaly, "should_be": "CGST+SGST" if intra else "IGST"}
    elif anomaly == "total_mismatch":
        delta = money(rng.choice([1, 9, 10, -10]) if hard else rng.choice([100, 1000, 450, 10000, 2500]))
        p["grand"] = money(p["grand"] + delta)
        p["words"] = amount_in_words(p["grand"])
        rec["anomaly"] = {"type": anomaly, "correct_grand": rec["true"]["grand"]}
    elif anomaly == "line_math":
        it = rng.choice(p["items"])
        wrong = money(it["taxable"] + (rng.choice([1, 9, 10, 90, -10]) if hard else rng.choice([100, 1000, 500, 10000])))
        it["taxable"] = wrong  # printed taxable value no longer equals qty x rate
        rec["anomaly"] = {"type": anomaly, "sno": it["sno"]}
    elif anomaly == "gstin_state":
        # GSTIN's first two digits are the state code; print one that contradicts the supplier's address
        other = rng.choice([s for s in STATES if s != supplier["state"] and s in CITIES])
        supplier["gstin"] = make_gstin(rng, other)
        rec["anomaly"] = {"type": anomaly, "gstin_state": other}
    rec["printed"] = p
    return rec


# ------------------------------------------------------------------ bank statement

def _narration(rng, kind, amount, d):
    ref = rng.randint(10**11, 10**12 - 1)
    if kind == "upi_dr":
        m = rng.choice(MERCHANTS)
        return f"UPI/DR/{ref}/{m}/{rng.choice(['YESB', 'HDFC', 'ICIC', 'PYTM', 'AXIS'])}/Payment", m
    if kind == "upi_cr":
        n = person(rng).upper()
        return f"UPI/CR/{ref}/{n}/{rng.choice(['SBIN', 'KKBK', 'HDFC'])}/Sent", n
    if kind == "salary":
        c = company(rng).upper()
        return f"NEFT CR-{rng.choice(['HDFC', 'CITI', 'ICIC'])}0000{rng.randint(100, 999)}-{c}-SALARY {d.strftime('%b').upper()}", c
    if kind == "atm":
        return f"ATM WDL/{rng.choice(['ANDHERI', 'KOTHRUD', 'MG ROAD', 'SALT LAKE', 'VIJAY NAGAR'])}/{ref % 1000000}", "ATM"
    if kind == "emi":
        lender = rng.choice(["BAJAJ FINANCE", "HDFC LTD", "TATA CAPITAL", "SBI CARDS"])
        return f"ACH D- {lender}-{ref % 10**8}", lender
    if kind == "neft_dr":
        n = person(rng).upper()
        return f"NEFT DR-{rng.choice(['SBIN', 'UTIB', 'BARB'])}0{rng.randint(10000, 99999)}-{n}-RENT", n
    if kind == "chq":
        return f"CHQ DEP/{rng.randint(100000, 999999)}/CLG", "CHEQUE"
    if kind == "interest":
        return "INT.PD:" + d.strftime("%d-%m-%Y"), "INTEREST"
    return "MISC", "MISC"


def statement(rng: random.Random, anomaly: str | None = None, hard: bool = False) -> dict:
    code, bank = rng.choice(BANKS)
    start = rand_date(rng, date(2026, 4, 1), 150)
    opening = money(rng.randint(5_000, 4_50_000) + rng.choice([0, 0.5, 0.25, 0.75]))
    n = rng.randint(26, 34) if hard else rng.randint(10, 18)
    span = 60 if hard else 30  # hard statements cover two months so every row keeps a unique date
    days = sorted(rng.sample(range(0, span), n))
    kinds = (["upi_dr"] * 6 + ["upi_cr"] * 2 + ["atm", "emi", "neft_dr", "chq", "salary"])
    rows, bal = [], opening
    for i, off in enumerate(days, 1):
        d = start + timedelta(days=off)
        kind = rng.choice(kinds)
        if kind in ("salary", "upi_cr", "chq"):
            amt = money({"salary": rng.randint(35_000, 2_40_000), "upi_cr": rng.randint(200, 25_000),
                         "chq": rng.randint(5_000, 1_50_000)}[kind])
            dr, cr = None, amt
        else:
            amt = money({"upi_dr": rng.randint(49, 9_999) + rng.choice([0, 0.5]), "atm": rng.choice([2000, 5000, 10000]),
                         "emi": rng.randint(4_000, 45_000), "neft_dr": rng.randint(8_000, 60_000)}[kind])
            amt = min(amt, bal - money(1)) if bal > 100 else amt
            if amt <= 0:
                amt, kind = money(rng.randint(200, 5000)), "upi_cr"
                dr, cr = None, amt
            else:
                dr, cr = amt, None
        bal = money(bal - (dr or 0) + (cr or 0))
        narr, party = _narration(rng, kind, amt, d)
        rows.append({"sno": i, "date": d, "narration": narr, "party": party, "kind": kind,
                     "ref": f"{rng.randint(10**9, 10**10 - 1)}", "debit": dr, "credit": cr, "balance": bal})
    acct = f"{rng.randint(10**10, 10**11 - 1)}"
    rec = {"family": "statement", "bank": bank, "ifsc": make_ifsc(rng, code), "holder": person(rng),
           "account": acct, "masked": "XXXXXXX" + acct[-4:], "branch": rng.choice(sum(CITIES.values(), [])),
           "period": (start, start + timedelta(days=span)), "opening": opening, "anomaly": None}
    printed_rows = [dict(r) for r in rows]
    closing = rows[-1]["balance"]
    if anomaly == "balance_error":
        k = rng.randint(2, len(rows) - 1)  # never first or last row
        printed_rows[k - 1]["balance"] = money(rows[k - 1]["balance"] + (rng.choice([1, -1, 9, 10, -10, 90]) if hard else rng.choice([1000, -1000, 100, 9000, -500, 10000])))
        rec["anomaly"] = {"type": anomaly, "sno": k}
    elif anomaly == "closing_mismatch":
        rec["anomaly"] = {"type": anomaly, "correct_closing": closing}
        closing = money(closing + (rng.choice([1, 10, -9]) if hard else rng.choice([1000, -2500, 500, 10000])))
    rec["rows"] = rows
    rec["printed"] = {"rows": printed_rows, "closing": closing}
    return rec


STATEMENT_ANOMALIES = ["balance_error", "closing_mismatch"]


# ------------------------------------------------------------------ cheque

def cheque(rng: random.Random, anomaly: str | None = None, hard: bool = False) -> dict:
    code, bank = rng.choice(BANKS)
    d = rand_date(rng, date(2026, 3, 1), 250)
    amount = money(rng.choice([rng.randint(500, 9_999), rng.randint(10_000, 99_999), rng.randint(1_00_000, 25_00_000)]))
    payee = rng.choice([person(rng), company(rng)])
    p = {"date": d, "payee": payee, "figures": amount, "words": amount_in_words(amount).replace("Rupees ", "")}
    rec = {"family": "cheque", "bank": bank, "ifsc": make_ifsc(rng, code),
           "branch": rng.choice(sum(CITIES.values(), [])), "cheque_no": f"{rng.randint(0, 999999):06d}",
           "account": f"{rng.randint(10**10, 10**11 - 1)}", "drawer": rng.choice([person(rng), company(rng)]),
           "micr": f"{rng.randint(100000000, 999999999)}", "amount": amount, "anomaly": None}
    if anomaly == "amount_mismatch":
        wrong = money(amount + rng.choice([1000, 10000, 100, 100000, -1000]))
        wrong = wrong if wrong > 0 else money(amount + 1000)
        if hard:
            wrong = transpose(amount, rng)
        p["words"] = amount_in_words(wrong).replace("Rupees ", "")
        rec["anomaly"] = {"type": anomaly, "words_value": wrong}
    rec["printed"] = p
    return rec


CHEQUE_ANOMALIES = ["amount_mismatch"]


# ------------------------------------------------------------------ financial statement (P&L)

PL_LINES = [("rev", "Revenue from operations"), ("oth", "Other income")]
PL_EXP = [("mat", "Cost of materials consumed"), ("emp", "Employee benefits expense"),
          ("fin", "Finance costs"), ("dep", "Depreciation and amortisation"), ("oexp", "Other expenses")]


def pnl(rng: random.Random, anomaly: str | None = None, hard: bool = False) -> dict:
    fy2 = rng.choice([2025, 2026])
    years = [f"FY {fy2 - 1}-{str(fy2)[2:]}", f"FY {fy2 - 2}-{str(fy2 - 1)[2:]}"]
    scale = rng.choice([1, 10, 100])  # revenue in lakh: ~1 cr to ~1000 cr
    base = Decimal(rng.randint(800, 9_000) * scale)
    growth = Decimal(rng.randint(-15, 40)) / 100
    cols = []
    for yi, g in enumerate([growth, Decimal(0)]):
        rev = money(base * (1 + g) if yi == 0 else base)
        oth = money(rev * Decimal(rng.randint(5, 40)) / 1000)
        mat = money(rev * Decimal(rng.randint(300, 600)) / 1000)
        emp = money(rev * Decimal(rng.randint(80, 200)) / 1000)
        fin = money(rev * Decimal(rng.randint(5, 60)) / 1000)
        dep = money(rev * Decimal(rng.randint(15, 60)) / 1000)
        oexp = money(rev * Decimal(rng.randint(60, 180)) / 1000)
        c = {"rev": rev, "oth": oth, "mat": mat, "emp": emp, "fin": fin, "dep": dep, "oexp": oexp}
        c["total_income"] = money(rev + oth)
        c["total_exp"] = money(mat + emp + fin + dep + oexp)
        c["pbt"] = money(c["total_income"] - c["total_exp"])
        c["tax"] = money(max(c["pbt"], Decimal(0)) * Decimal("0.2517"))
        c["pat"] = money(c["pbt"] - c["tax"])
        cols.append(c)
    rec = {"family": "pnl", "company": company(rng).replace("& Co.", "Limited"), "years": years,
           "unit": "lakh", "true": [dict(c) for c in cols], "anomaly": None}
    printed = [dict(c) for c in cols]
    if anomaly == "subtotal_mismatch":
        yi = rng.choice([0, 1])
        key = rng.choice(["total_exp", "total_income"])
        printed[yi][key] = money(printed[yi][key] + (rng.choice([1, -1, 10, -9]) if hard else rng.choice([100, -100, 50, 250, 1000])))
        rec["anomaly"] = {"type": anomaly, "year": years[yi], "line": key}
    rec["printed"] = {"cols": printed}
    return rec


PNL_ANOMALIES = ["subtotal_mismatch"]


# ------------------------------------------------------------------ chart

def chart(rng: random.Random, anomaly: str | None = None, hard: bool = False) -> dict:
    fy = rng.choice([2025, 2026])
    all_q = [f"Q{q} FY{str(y)[2:]}" for y in (fy - 1, fy) for q in (1, 2, 3, 4)]
    quarters = all_q if hard else all_q[rng.randint(0, 2):][:rng.randint(5, 6)]
    base = rng.randint(80, 900)
    rev = []
    v = base
    for _ in quarters:
        v = max(20, v * (1 + rng.uniform(-0.12, 0.18)))
        rev.append(round(v, 1))
    margin = [round(rng.uniform(6, 28), 1) for _ in quarters]
    if len(set(rev)) != len(rev) or len(set(margin)) != len(margin):
        return chart(rng, anomaly, hard)
    rec = {"family": "chart", "company": company(rng), "quarters": quarters,
           "revenue": rev, "margin": margin, "unit": "crore",
           "labels": rng.random() < (0.3 if hard else 0.6), "kind": rng.choice(["bar", "bar_line"]), "anomaly": None,
           "printed": {}}
    return rec


GENERATORS = {"invoice": (invoice, INVOICE_ANOMALIES), "statement": (statement, STATEMENT_ANOMALIES),
              "cheque": (cheque, CHEQUE_ANOMALIES), "pnl": (pnl, PNL_ANOMALIES), "chart": (chart, [])}


def make_record(family: str, seed: int, anomaly_rate: float = 0.45) -> dict:
    rng = random.Random(f"{family}:{seed}")
    gen, anomalies = GENERATORS[family]
    anomaly = rng.choice(anomalies) if anomalies and rng.random() < anomaly_rate else None
    hard = random.Random(f"hard:{family}:{seed}").random() < 0.5  # separate stream: easy records unchanged
    rec = gen(rng, anomaly, hard)
    rec["hard"] = hard
    rec["seed"] = seed
    rec["layout"] = rng.choice(["classic", "modern", "ledger"])
    rec["bilingual"] = rng.random() < 0.35
    return rec
