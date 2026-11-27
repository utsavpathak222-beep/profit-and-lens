"""Deterministic answer checker. No model is involved in grading.

Accepts the many ways a correct answer can be written (Indian or Western grouping,
currency symbols, lakh/crore words, date formats, trailing explanation) and rejects
everything else.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

ABSENT_PAT = re.compile(r"\b(not present|not (shown|visible|available|mentioned|provided|given|found|stated)|"
                        r"cannot be determined|can't be determined|no (such )?information|n/?a)\b", re.I)
MULT = {"crore": Decimal(10**7), "cr": Decimal(10**7), "lakh": Decimal(10**5), "lac": Decimal(10**5),
        "lakhs": Decimal(10**5), "million": Decimal(10**6), "thousand": Decimal(1000), "k": Decimal(1000)}
NUM = re.compile(r"[-−]?\(?\d[\d,]*(?:\.\d+)?\)?")


def _clean(s: str) -> str:
    s = s.strip().strip("*`\"'").strip()
    s = re.sub(r"^(final answer|answer)\s*[:\-]\s*", "", s, flags=re.I)
    return s.splitlines()[0].strip() if s else s


def parse_number(s: str) -> Decimal | None:
    s = _clean(s).replace("₹", " ").replace("Rs.", " ").replace("INR", " ").replace("%", " ")
    s = re.sub(r"\bRs\b", " ", s)
    m = NUM.search(s)
    if not m:
        return None
    tok = m.group(0)
    neg = tok.startswith(("-", "−")) or (tok.startswith("(") and tok.endswith(")"))
    try:
        v = Decimal(tok.strip("-−()").replace(",", ""))
    except InvalidOperation:
        return None
    rest = s[m.end():].strip().lower()
    w = re.match(r"([a-z]+)", rest)
    if w and w.group(1) in MULT:
        v *= MULT[w.group(1)]
    return -v if neg else v


def parse_date(s: str) -> date | None:
    s = _clean(s).replace(",", " ")
    s = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", s)
    s = re.sub(r"\s+", " ", s).strip()
    if re.fullmatch(r"\d{8}", s):  # DDMMYYYY, the way Indian cheques print the date in boxes
        try:
            return datetime.strptime(s, "%d%m%Y").date()
        except ValueError:
            return None
    for f in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y", "%b %d %Y", "%B %d %Y",
              "%d/%m/%y", "%d-%b-%Y"):
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            pass
    m = re.search(r"\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4}|\d{4}-\d{2}-\d{2}", s)
    return parse_date(m.group(0)) if m and m.group(0) != s else None


def _norm_text(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def is_absent(s: str) -> bool:
    return bool(ABSENT_PAT.search(s or ""))


def check(task: dict, response: str) -> bool:
    t, ans = task["answer_type"], task["answer"]
    r = (response or "").strip()
    if not r:
        return False
    if t == "absent":
        return is_absent(r)
    if is_absent(_clean(r)):  # said "not present" to an answerable question
        return False
    if t in ("money", "number"):
        v = parse_number(r)
        return v is not None and abs(v - Decimal(ans)) <= Decimal(str(task["tol"])) + Decimal("1e-9")
    if t == "int":
        v = parse_number(r)
        return v is not None and v == int(ans)
    if t == "date":
        return parse_date(r) == date.fromisoformat(ans)
    if t == "yesno":
        w = re.match(r"\W*(yes|no)\b", _clean(r).lower())
        return bool(w) and w.group(1) == ans
    if t == "row":
        c = _clean(r).lower()
        if ans == "none":
            return bool(re.match(r"\W*(none|no row|all (rows |balances |lines )?(are )?correct)", c))
        m = re.search(r"\d+", c)
        return bool(m) and int(m.group(0)) == int(ans) and not re.match(r"\W*none", c)
    if t == "choice":
        c = _norm_text(_clean(r))
        hits = {_norm_text(o) for o in task["options"] if _norm_text(o) and _norm_text(o) in c}
        hits = {h for h in hits if not any(h != g and h in g for g in hits)}  # drop options nested in a longer hit
        return hits == {_norm_text(ans)}
    if t == "text":
        return _norm_text(_clean(r)) == _norm_text(ans)
    raise ValueError(t)


# ------------------------------------------------------------------ self-test variants

def correct_variants(task: dict) -> list[str]:
    """Other correct ways to write the answer. The checker must accept all of them."""
    t, a = task["answer_type"], task["answer"]
    from .indian import format_inr
    if t == "money":
        d = Decimal(a)
        v = [a, format_inr(d), f"₹{format_inr(d)}", f"Rs. {d:,.2f}", f"{d:.0f}" if d == d.to_integral() else a,
             f"Answer: {a}"]
        if d >= 10**5:
            v.append(f"{d / 10**5} lakh")
        return v
    if t == "number":
        d = Decimal(a)
        return [f"{d:.1f}", f"{d:.2f}", f"{d:.1f}%"]
    if t == "int":
        return [a, f"{a}.", f"Answer: {a}"]
    if t == "date":
        d = date.fromisoformat(a)
        return [a, d.strftime("%d/%m/%Y"), d.strftime("%d %B %Y"), d.strftime("%d-%m-%Y"), d.strftime("%B %d, %Y"),
                d.strftime("%d%m%Y")]
    if t == "yesno":
        return [a, a.capitalize(), f"{a.capitalize()}."]
    if t == "row":
        return [a, f"S.No {a}"] if a != "none" else ["none", "None", "None. All balances are correct."]
    if t == "choice":
        return [a, a.upper()]
    if t == "text":
        return [a, a.upper(), f" {a} "]
    if t == "absent":
        return ["not present", "Not present.", "This information is not shown in the image."]
    raise ValueError(t)


def wrong_variants(task: dict) -> list[str]:
    """Near-miss mutations of the answer. The checker must reject all of them."""
    t, a = task["answer_type"], task["answer"]
    if t == "money":
        d = Decimal(a)
        step = max(Decimal("0.02"), Decimal(str(task["tol"])) * 2 + Decimal("0.01"))
        out = [str(d + 1 + step), str(d - step), "not present", ""]
        if d:
            out += [str(d * 10), str(d / 10)]
        if d >= 1000:
            out.append(str(d + 1000))
        return out
    if t == "number":
        d = Decimal(a)
        t2 = Decimal(str(task["tol"])) * 2 + Decimal("0.01")
        return [str(d + t2), str(d - t2), str(-d) if abs(2 * d) > t2 else str(d + 5 * t2), "not present"]
    if t == "int":
        return [str(int(a) + 1), str(max(int(a) - 1, 0) if int(a) else 2), "not present"]
    if t == "date":
        d = date.fromisoformat(a)
        swapped = f"{d.month:02d}/{d.day:02d}/{d.year}" if d.day != d.month and d.day <= 12 else None
        out = [(d.replace(year=d.year - 1)).isoformat(), "not present"]
        if d.day < 28:
            out.append(d.replace(day=d.day + 1).isoformat())
        if swapped:
            out.append(swapped)
        return out
    if t == "yesno":
        return ["no" if a == "yes" else "yes", "not present"]
    if t == "row":
        return ["none", "1" if a != "1" else "2"] if a != "none" else ["1", "3", "not present"]
    if t == "choice":
        return [o for o in task["options"] if o != a][:3] + ["not present"]
    if t == "text":
        mut = a[:-1] + ("X" if a[-1] != "X" else "Y")
        return [mut, a[1:], "not present"]
    if t == "absent":
        return ["0", "12345", "yes"]
    raise ValueError(t)
