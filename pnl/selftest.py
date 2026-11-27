"""Checker mutation test.

For every question template over N records per family, the checker must accept every
correctly formatted variant of the reference answer (Indian grouping, symbols, lakh words,
date formats) and reject every near-miss mutation (off by one paisa-step, x10, swapped
day and month, opposite yes/no, wrong row, "not present"). Exits non-zero on any failure.
"""
from __future__ import annotations

import argparse
import json
import sys

from .check import check, correct_variants, wrong_variants
from .questions import questions_for
from .records import make_record

FAMILIES = ["invoice", "statement", "cheque", "pnl", "chart"]


def main(records: int) -> int:
    tasks = variants = 0
    fails = []
    for fam in FAMILIES:
        for seed in range(records):
            for q in questions_for(make_record(fam, seed)):
                tasks += 1
                for v in correct_variants(q):
                    variants += 1
                    if not check(q, v):
                        fails.append({"kind": "wrongly_rejected", "family": fam, "type": q["answer_type"],
                                      "answer": q["answer"], "variant": v})
                for v in wrong_variants(q):
                    variants += 1
                    if check(q, v):
                        fails.append({"kind": "wrongly_accepted", "family": fam, "type": q["answer_type"],
                                      "answer": q["answer"], "variant": v})
    print(json.dumps({"tasks": tasks, "variants": variants, "failures": len(fails), "examples": fails[:10]}, indent=2))
    return 1 if fails else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", type=int, default=1000)
    sys.exit(main(ap.parse_args().records))
