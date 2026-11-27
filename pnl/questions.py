"""Question templates. Every reference answer is computed from the record (never from a model).

A question is a dict:
  capability   read | numerals | count | compute | audit | chart | unanswerable
  question     prompt text
  answer_type  money | number | int | text | date | yesno | choice | row | absent
  answer       canonical answer (string)
  tol          absolute tolerance for money/number
  evidence     data-ev keys that must be visible and legible for the task to be fair
  options      for choice questions
"""
from __future__ import annotations

import random
from datetime import timedelta
from decimal import Decimal

from .indian import STATES

ABSENT = "not present"


def Q(capability, question, answer_type, answer, evidence, tol=0.0, options=None):
    return {"capability": capability, "question": question, "answer_type": answer_type,
            "answer": str(answer), "tol": float(tol), "evidence": list(evidence), "options": options}


def _d(x) -> str:
    return f"{Decimal(x):.2f}"


# ------------------------------------------------------------------ invoice

def invoice_qs(r: dict, rng: random.Random) -> list[dict]:
    p, items = r["printed"], r["printed"]["items"]
    n = len(items)
    out = [
        rng.choice([
            Q("read", "What is the invoice number?", "text", r["invoice_no"], ["invoice_no"]),
            Q("read", "What is the supplier's GSTIN?", "text", r["supplier"]["gstin"], ["supplier_gstin"]),
            Q("read", "What is the invoice date?", "date", r["date"].isoformat(), ["date"]),
        ]),
        Q("numerals", "What is the grand total of this invoice in rupees? Give a plain number.", "money",
          _d(p["grand"]), ["grand"], tol=0.005),
    ]
    rate = rng.choice(sorted({it["gst_rate"] for it in items}))
    cnt = sum(1 for it in items if it["gst_rate"] == rate)
    out.append(rng.choice([
        Q("count", f"How many line items are charged GST at {rate}%?", "int", cnt,
          [f"gst_{it['sno']}" for it in items]),
        Q("count", "How many line items does this invoice have?", "int", n, [f"row_{it['sno']}" for it in items]),
    ]))
    tax = p["cgst"] + p["sgst"] + p["igst"]
    big = max(items, key=lambda it: it["taxable"])
    out.append(rng.choice([
        Q("compute", "What is the total GST charged on this invoice (CGST + SGST + IGST), in rupees?", "money",
          _d(tax), ["total_cgst", "total_sgst", "total_igst"], tol=0.005),
        Q("compute", f"What is the total GST (CGST + SGST + IGST) on line item {big['sno']}, in rupees?", "money",
          _d(big["cgst"] + big["sgst"] + big["igst"]),
          [f"cgst_{big['sno']}", f"sgst_{big['sno']}", f"igst_{big['sno']}"], tol=0.005),
    ]))
    a = r["anomaly"]["type"] if r["anomaly"] else None
    audits = {
        "words_mismatch": Q("audit", "Does the amount in words match the grand total in figures? Answer yes or no.",
                            "yesno", "no" if a == "words_mismatch" else "yes", ["words", "grand"]),
        "tax_type_wrong": Q("audit", "Under GST, a supply within one state attracts CGST + SGST and a supply to "
                            "another state attracts IGST. Compare the supplier's state with the place of supply: is "
                            "the tax type charged on this invoice correct? Answer yes or no.", "yesno",
                            "no" if a == "tax_type_wrong" else "yes", ["supplier_gstin", "pos", "total_cgst", "total_igst"]),
        "total_mismatch": Q("audit", "Does the grand total equal the total taxable value plus all GST plus the round "
                            "off? Answer yes or no.", "yesno", "no" if a == "total_mismatch" else "yes",
                            ["total_taxable", "total_cgst", "total_sgst", "total_igst", "grand"]),
        "line_math": Q("audit", "Which line item's taxable value is not equal to Qty x Rate? Answer with the S.No, "
                       "or none if every line is correct.", "row", r["anomaly"]["sno"] if a == "line_math" else "none",
                       [f"qty_{it['sno']}" for it in items] + [f"rate_{it['sno']}" for it in items]
                       + [f"taxable_{it['sno']}" for it in items]),
    }
    audits["gstin_state"] = Q("audit", "The first two digits of a GSTIN are the state code of the registered business. "
                              "Does the supplier's GSTIN state code match the state in the supplier's address? "
                              "Answer yes or no.", "yesno", "no" if a == "gstin_state" else "yes",
                              ["supplier_gstin", "supplier_addr"])
    out.append(audits[a] if a else audits[rng.choice(list(audits))])
    if r.get("hard"):
        rates = [g for g in sorted({it["gst_rate"] for it in items}) if sum(it["gst_rate"] == g for it in items) >= 2]
        if rates:
            g = rng.choice(rates)
            sel = [it for it in items if it["gst_rate"] == g]
            out.append(Q("compute", f"What is the total taxable value, as printed, of all line items charged GST at {g}%?",
                         "money", _d(sum(it["taxable"] for it in sel)),
                         [f"gst_{it['sno']}" for it in items] + [f"taxable_{it['sno']}" for it in sel], tol=0.005))
        taxes = sorted(((it["cgst"] + it["sgst"] + it["igst"], it["sno"]) for it in items), reverse=True)
        if taxes[0][0] != taxes[1][0]:
            out.append(Q("compute", "Which line item carries the largest GST amount (CGST + SGST + IGST)? Answer with "
                         "the S.No.", "row", taxes[0][1],
                         [f"{k}_{it['sno']}" for it in items for k in ("cgst", "sgst", "igst")]))
        x = rng.choice(items)
        xt = x["cgst"] + x["sgst"] + x["igst"]
        tot_ev = ["total_cgst", "total_sgst", "total_igst"]
        out.append(rng.choice([
            Q("compute", f"If line item {x['sno']} were removed from this invoice, what would the total GST (CGST + SGST "
              "+ IGST) be, in rupees?", "money", _d(tax - xt),
              tot_ev + [f"{k}_{x['sno']}" for k in ("cgst", "sgst", "igst")], tol=0.005),
            Q("compute", "What is the effective GST rate on this invoice: total GST as a percentage of the total taxable "
              "value? Give a number with one decimal place.", "number", f"{tax / p['taxable'] * 100:.2f}",
              tot_ev + ["total_taxable"], tol=0.1),
            Q("count", "What is the total quantity across all line items?", "int", sum(it["qty"] for it in items),
              [f"qty_{it['sno']}" for it in items]),
        ]))
    out.append(rng.choice([
        Q("unanswerable", "What is the e-way bill number on this invoice?", "absent", ABSENT, []),
        Q("unanswerable", "What is the buyer's phone number?", "absent", ABSENT, []),
    ]))
    return out


# ------------------------------------------------------------------ statement

def statement_qs(r: dict, rng: random.Random) -> list[dict]:
    rows, p = r["rows"], r["printed"]
    prow = p["rows"]
    k = rng.choice(prow)
    out = [
        rng.choice([
            Q("read", "What is the account holder's name?", "text", r["holder"], ["holder"]),
            Q("read", "What is the IFSC code of the branch?", "text", r["ifsc"], ["ifsc"]),
            Q("read", f"What is the date of transaction S.No {k['sno']}?", "date", k["date"].isoformat(),
              [f"date_{k['sno']}"]),
        ]),
        rng.choice([
            Q("numerals", "What is the closing balance shown in the summary, in rupees? Give a plain number.",
              "money", _d(p["closing"]), ["closing"], tol=0.005),
            Q("numerals", "What is the opening balance, in rupees? Give a plain number.", "money",
              _d(r["opening"]), ["opening"], tol=0.005),
        ]),
    ]
    credits = [x for x in prow if x["credit"]]
    upi_dr = [x for x in rows if x["kind"] == "upi_dr"]
    out.append(rng.choice([
        Q("count", "How many credit (deposit) transactions are there in this statement?", "int", len(credits),
          [f"cr_{x['sno']}" for x in prow]),
        Q("count", "How many UPI debit payments are there in this statement?", "int", len(upi_dr),
          [f"narr_{x['sno']}" for x in prow]),
    ]))
    big = max((x for x in prow if x["debit"]), key=lambda x: x["debit"])
    out.append(rng.choice([
        Q("compute", "What is the total amount of all UPI debit payments, in rupees?", "money",
          _d(sum(x["debit"] for x in upi_dr)), [f"narr_{x['sno']}" for x in prow] + [f"dr_{x['sno']}" for x in upi_dr],
          tol=0.005),
        Q("compute", "What is the largest single withdrawal amount, in rupees?", "money", _d(big["debit"]),
          [f"dr_{x['sno']}" for x in prow], tol=0.005),
    ]))
    a = r["anomaly"]["type"] if r["anomaly"] else None
    audits = {
        "balance_error": Q("audit", "At most one printed running balance is a typo: every other row follows from the "
                           "opening balance and the transactions. Which row's balance is wrong? Answer with the S.No, "
                           "or none if all balances are correct.", "row",
                           r["anomaly"]["sno"] if a == "balance_error" else "none",
                           ["opening"] + [f"bal_{x['sno']}" for x in prow] + [f"dr_{x['sno']}" for x in prow]
                           + [f"cr_{x['sno']}" for x in prow]),
        "closing_mismatch": Q("audit", "Does the closing balance in the summary match the balance on the last "
                              "transaction row? Answer yes or no.", "yesno", "no" if a == "closing_mismatch" else "yes",
                              ["closing", f"bal_{prow[-1]['sno']}"]),
    }
    out.append(audits[a] if a else audits[rng.choice(list(audits))])
    if r.get("hard"):
        i0 = rng.randrange(0, len(prow) - 10)
        win = prow[i0:i0 + rng.randint(8, 12)]
        d1, d2 = win[0]["date"], win[-1]["date"]
        out.append(Q("compute", f"What is the total of all withdrawals (debits) dated from {d1.strftime('%d %b %Y')} to "
                     f"{d2.strftime('%d %b %Y')}, both days included, in rupees?", "money",
                     _d(sum((x["debit"] or 0) for x in win)),
                     [f"date_{x['sno']}" for x in prow] + [f"dr_{x['sno']}" for x in win], tol=0.005))
        amts = sorted(x["debit"] or x["credit"] for x in prow)
        gaps = [(amts[j + 1] - amts[j], j) for j in range(len(amts) - 1) if 0.25 < j / len(amts) < 0.75]
        gap, j = max(gaps)
        thr = int((amts[j] + amts[j + 1]) / 2 / 100) * 100
        if amts[j] < thr < amts[j + 1]:
            out.append(Q("count", f"How many transactions (debits and credits together) are for more than "
                         f"₹{thr:,}?", "int", sum(1 for x in amts if x > thr),
                         [f"dr_{x['sno']}" for x in prow] + [f"cr_{x['sno']}" for x in prow]))
        if a != "balance_error":
            low = min(prow, key=lambda x: x["balance"])
            out.append(Q("compute", "On which date was the running balance at its lowest?", "date",
                         low["date"].isoformat(), [f"bal_{x['sno']}" for x in prow] + [f"date_{x['sno']}" for x in prow]))
        wk = [x for x in prow if x["debit"] and x["date"].weekday() >= 5]
        if wk:
            out.append(Q("compute", "What is the total of all withdrawals (debits) made on a Saturday or Sunday, in "
                         "rupees? Work out the day of the week from each date.", "money", _d(sum(x["debit"] for x in wk)),
                         [f"date_{x['sno']}" for x in prow] + [f"dr_{x['sno']}" for x in wk], tol=0.005))
        dates = {x["date"] for x in prow}
        gaps = [prow[j]["date"] + timedelta(days=1) for j in range(len(prow) - 1)
                if (prow[j + 1]["date"] - prow[j]["date"]).days >= 2]
        if gaps:
            d = rng.choice(gaps)
            last = [x for x in prow if x["date"] < d][-1]
            if d not in dates and not (a == "balance_error" and r["anomaly"]["sno"] == last["sno"]):
                out.append(Q("compute", f"What was the account balance at the end of {d.strftime('%d %b %Y')}, in rupees?",
                             "money", _d(last["balance"]),
                             [f"date_{x['sno']}" for x in prow] + [f"bal_{last['sno']}"], tol=0.005))
    out.append(rng.choice([
        Q("unanswerable", "What is the account holder's registered mobile number?", "absent", ABSENT, []),
        Q("unanswerable", "What is the account holder's PAN?", "absent", ABSENT, []),
    ]))
    return out


# ------------------------------------------------------------------ cheque

def cheque_qs(r: dict, rng: random.Random) -> list[dict]:
    p = r["printed"]
    out = [
        rng.choice([
            Q("read", "Who is the payee of this cheque?", "text", p["payee"], ["payee"]),
            Q("read", "What is the IFSC code printed on this cheque?", "text", r["ifsc"], ["ifsc"]),
            Q("read", "What is the date on this cheque?", "date", p["date"].isoformat(), ["date"]),
        ]),
        Q("numerals", "What amount is written in figures on this cheque, in rupees? Give a plain number.", "money",
          _d(p["figures"]), ["figures"], tol=0.005),
        Q("audit", "Does the amount in words match the amount in figures? Answer yes or no.", "yesno",
          "no" if r["anomaly"] else "yes", ["words", "figures"]),
    ]
    # cheque validity: 3 months from the cheque date (RBI). Stay >= 5 days away from the boundary.
    d = p["date"]
    m = d.month + 3
    expiry = d.replace(year=d.year + (m - 1) // 12, month=(m - 1) % 12 + 1, day=min(d.day, 28))
    off = rng.choice([-1, 1]) * rng.randint(5, 40)
    present = expiry + timedelta(days=off)
    out.append(Q("compute", f"A cheque in India is valid for three months from its date. If this cheque is presented "
                 f"on {present.strftime('%d %B %Y')}, is it still valid? Answer yes or no.", "yesno",
                 "yes" if off < 0 else "no", ["date"]))
    out.append(rng.choice([
        Q("unanswerable", "What is the drawer's PAN?", "absent", ABSENT, []),
        Q("unanswerable", "What is the drawer's phone number?", "absent", ABSENT, []),
    ]))
    return out


# ------------------------------------------------------------------ P&L

def pnl_qs(r: dict, rng: random.Random) -> list[dict]:
    c, y = r["printed"]["cols"], r["years"]
    yi = rng.choice([0, 1])
    out = [
        Q("read", f"What is the revenue from operations for {y[yi]}, in rupees lakh as shown?", "money",
          _d(c[yi]["rev"]), [f"rev_{yi}", f"year_{yi}"], tol=0.005),
        Q("numerals", f"What is the profit for the year {y[yi]} in rupees (not lakh)? Give a plain number.", "money",
          _d(c[yi]["pat"] * 100000), [f"pat_{yi}", "unit", f"year_{yi}"], tol=0.5),
    ]
    growth = (c[0]["rev"] - c[1]["rev"]) / c[1]["rev"] * 100
    margin = c[yi]["pat"] / c[yi]["rev"] * 100
    out.append(rng.choice([
        Q("compute", f"By what percentage did revenue from operations change from {y[1]} to {y[0]}? Give a number "
          "with one decimal place (negative for a decline).", "number", f"{growth:.2f}", ["rev_0", "rev_1"], tol=0.1),
        Q("compute", f"What is the net profit margin for {y[yi]} (profit for the year as a percentage of revenue "
          "from operations)? Give a number with one decimal place.", "number", f"{margin:.2f}",
          [f"pat_{yi}", f"rev_{yi}"], tol=0.1),
    ]))
    from .records import PL_EXP
    rose = sum(1 for k, _ in PL_EXP if c[0][k] > c[1][k])
    out.append(Q("count", f"How many of the five expense lines are higher in {y[0]} than in {y[1]}?", "int", rose,
                 [f"{k}_{i}" for k, _ in PL_EXP for i in (0, 1)]))
    opts = [f"Total income, {y[0]}", f"Total expenses, {y[0]}", f"Total income, {y[1]}", f"Total expenses, {y[1]}", "none"]
    ans = "none"
    if r["anomaly"]:
        ans = f"{'Total income' if r['anomaly']['line'] == 'total_income' else 'Total expenses'}, {r['anomaly']['year']}"
    out.append(Q("audit", "One subtotal may not equal the sum of the lines above it. Which one is wrong? Answer with "
                 "exactly one of: " + "; ".join(opts) + ".", "choice", ans,
                 [f"{k}_{i}" for k in ("rev", "oth", "total_income", "mat", "emp", "fin", "dep", "oexp", "total_exp")
                  for i in (0, 1)], options=opts))
    if r.get("hard"):
        g = sorted(((c[0][k] - c[1][k]) / c[1][k], lab) for k, lab in PL_EXP)
        if g[-1][0] - g[-2][0] > Decimal("0.005"):
            labs = [lab for _, lab in PL_EXP]
            out.append(Q("compute", f"Which expense line grew the most in percentage terms from {y[1]} to {y[0]}? Answer "
                         "with exactly one of: " + "; ".join(labs) + ".", "choice", g[-1][1],
                         [f"{k}_{i}" for k, _ in PL_EXP for i in (0, 1)], options=labs))
        out.append(rng.choice([
            Q("compute", f"What would the profit before tax for {y[yi]} have been if finance costs were zero, in rupees "
              "lakh as shown?", "money", _d(c[yi]["pbt"] + c[yi]["fin"]), [f"pbt_{yi}", f"fin_{yi}"], tol=0.005),
            Q("compute", f"What share of total expenses in {y[yi]} is employee benefits expense, in percent? Give a "
              "number with one decimal place.", "number", f"{c[yi]['emp'] / c[yi]['total_exp'] * 100:.2f}",
              [f"emp_{yi}", f"total_exp_{yi}"], tol=0.1),
        ]))
    out.append(rng.choice([
        Q("unanswerable", f"What is the basic earnings per share for {y[0]}?", "absent", ABSENT, []),
        Q("unanswerable", "What is the dividend per share declared for the year?", "absent", ABSENT, []),
    ]))
    return out


# ------------------------------------------------------------------ chart

def chart_qs(r: dict, rng: random.Random) -> list[dict]:
    q, rev, mar, lab = r["quarters"], r["revenue"], r["margin"], r["labels"]
    n = len(q)
    span = max(rev)  # axis runs from 0 to about max(rev)
    out = []
    i = rng.randrange(n)
    if lab:
        out.append(Q("chart", f"What was the revenue in {q[i]}, in rupees crore?", "number", rev[i], [f"rev_{i}", f"q_{i}"],
                     tol=0.05))
    else:
        out.append(Q("chart", f"Estimate the revenue in {q[i]}, in rupees crore, from the chart.", "number", rev[i],
                     [f"bar_{i}", f"q_{i}"],
                     tol=round((0.025 if r.get("hard") else 0.04) * span, 1)))
    srt = sorted(rev, reverse=True)
    if lab or (srt[0] - srt[1]) > 0.03 * span:  # only ask if the answer is visually decidable
        top = q[rev.index(srt[0])]
        out.append(Q("chart", "In which quarter was revenue the highest? Answer with the quarter label.", "choice", top,
                     [f"bar_{j}" for j in range(n)] + [f"q_{j}" for j in range(n)], options=q))
    diffs = [rev[j] - rev[j - 1] for j in range(1, n)]
    if lab or all(abs(d) > 0.03 * span for d in diffs):
        out.append(Q("count", "In how many quarters did revenue fall compared with the previous quarter?", "int",
                     sum(1 for d in diffs if d < 0), [f"bar_{j}" for j in range(n)]))
    if lab:
        g = (rev[-1] - rev[0]) / rev[0] * 100
        out.append(Q("compute", f"By what percentage did revenue change from {q[0]} to {q[-1]}? Give a number with one "
                     "decimal place (negative for a decline).", "number", f"{g:.2f}", ["rev_0", f"rev_{n - 1}"], tol=0.15))
    if r["kind"] == "bar_line":
        j = rng.randrange(n)
        if lab:
            out.append(Q("chart", f"What was the EBITDA margin in {q[j]}, in percent?", "number", mar[j],
                         [f"mar_{j}", f"q_{j}"], tol=0.05))
        else:
            out.append(Q("chart", f"Estimate the EBITDA margin in {q[j]}, in percent, from the chart.", "number", mar[j],
                         [f"q_{j}"], tol=1.5))
    if r.get("hard"):
        if lab:
            out.append(Q("compute", "What is the average quarterly revenue across all quarters shown, in rupees crore? "
                         "Give a number with one decimal place.", "number", f"{sum(rev) / n:.2f}",
                         [f"rev_{j}" for j in range(n)], tol=0.1))
        else:
            out.append(Q("chart", "Estimate the difference between the highest and the lowest quarterly revenue, in "
                         "rupees crore, from the chart.", "number", f"{max(rev) - min(rev):.2f}",
                         [f"bar_{j}" for j in range(n)], tol=round(0.04 * span, 1)))
            inc = sorted(((diffs[j], j + 1) for j in range(n - 1)), reverse=True)
            if inc[0][0] > 0 and inc[0][0] - inc[1][0] > 0.04 * span:
                out.append(Q("chart", "Between which two consecutive quarters did revenue rise the most? Answer with the "
                             "later quarter's label.", "choice", q[inc[0][1]],
                             [f"bar_{j}" for j in range(n)] + [f"q_{j}" for j in range(n)], options=q))
    nxt = _next_quarter(q[-1])
    out.append(rng.choice([
        Q("unanswerable", f"What was the revenue in {nxt}?", "absent", ABSENT, []),
        Q("unanswerable", "What was the net profit in the latest quarter shown?", "absent", ABSENT, [])
        if r["kind"] == "bar" else Q("unanswerable", f"What was the revenue in {nxt}?", "absent", ABSENT, []),
    ]))
    return out


def _next_quarter(label: str) -> str:
    qn, fy = int(label[1]), int(label[-2:])
    return f"Q1 FY{fy + 1:02d}" if qn == 4 else f"Q{qn + 1} FY{fy:02d}"


QUESTIONS = {"invoice": invoice_qs, "statement": statement_qs, "cheque": cheque_qs, "pnl": pnl_qs, "chart": chart_qs}

PROMPT_SUFFIX = ("\n\nAnswer using only what is visible in the image. Reply with the final answer only, no explanation. "
                 "Write amounts as plain numbers without currency symbols. "
                 "If the image does not contain the information needed, reply exactly: not present")


def questions_for(rec: dict) -> list[dict]:
    rng = random.Random(f"q:{rec['family']}:{rec['seed']}")
    return QUESTIONS[rec["family"]](rec, rng)
