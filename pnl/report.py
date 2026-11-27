"""Build results/report.html and results/summary.json from scored results.

    python -m pnl.report --results results --tasks tasks
"""
from __future__ import annotations

import argparse
import html
import json
import os
import random
from collections import defaultdict
from pathlib import Path

CAP_ORDER = ["read", "numerals", "count", "compute", "audit", "chart", "unanswerable"]
CAP_DESC = {
    "read": "Read a printed field exactly (GSTIN, IFSC, invoice number, date)",
    "numerals": "Read amounts in Indian digit grouping and lakh units as plain numbers",
    "count": "Count rows that meet a condition",
    "compute": "Multi-step arithmetic or rule application over several fields",
    "audit": "Spot an injected inconsistency, or confirm there is none",
    "chart": "Read values and rankings off a bar or line chart",
    "unanswerable": "Say 'not present' when the image does not hold the answer",
}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return max(0.0, c - h), min(1.0, c + h)


def _acc(rows):
    k, n = sum(r["correct"] for r in rows), len(rows)
    lo, hi = wilson(k, n)
    return {"n": n, "correct": k, "acc": round(k / n, 4) if n else None, "ci95": [round(lo, 3), round(hi, 3)]}


def summarize(scored: list[dict]) -> dict:
    by = lambda key: {v: _acc([r for r in scored if r[key] == v]) for v in sorted({r[key] for r in scored}, key=str)}
    out = {"overall": _acc(scored), "by_capability": by("capability"), "by_family": by("family"),
           "by_level": by("level")}
    # paired robustness on ladder documents: same question, same document, level 0 vs level 3
    lad = defaultdict(dict)
    for r in scored:
        if r["ladder"]:
            lad[r["id"].rsplit("-", 2)[0] + "-" + r["id"].rsplit("-", 1)[1]][r["level"]] = r["correct"]
    pairs = [v for v in lad.values() if 0 in v and 3 in v]
    out["ladder"] = {"pairs": len(pairs), "l0_acc": round(sum(v[0] for v in pairs) / len(pairs), 4) if pairs else None,
                     "l3_acc": round(sum(v[3] for v in pairs) / len(pairs), 4) if pairs else None,
                     "broke_under_degradation": sum(1 for v in pairs if v[0] and not v[3]),
                     "fixed_under_degradation": sum(1 for v in pairs if v[3] and not v[0])}
    # audit: misses (anomaly present, model said fine) vs false alarms (clean, model flagged)
    aud = [r for r in scored if r["capability"] == "audit"]
    clean_ans = {"yes", "none"}
    pos = [r for r in aud if r["answer"] not in clean_ans]
    neg = [r for r in aud if r["answer"] in clean_ans]
    out["audit"] = {"anomalies": len(pos), "caught": sum(r["correct"] for r in pos),
                    "clean": len(neg), "false_alarms": sum(not r["correct"] for r in neg)}
    # hallucination: answered something for an unanswerable question; and over-refusal on answerable ones
    from .check import is_absent
    un = [r for r in scored if r["capability"] == "unanswerable"]
    ans = [r for r in scored if r["capability"] != "unanswerable"]
    out["hallucination_rate"] = round(sum(not r["correct"] for r in un) / len(un), 4) if un else None
    out["false_refusal_rate"] = round(sum(is_absent(r["response"] or "") for r in ans) / len(ans), 4) if ans else None
    return out


def _bar(a):
    if a is None:
        return ""
    return (f"<div class='bar'><span style='width:{a * 100:.1f}%'></span></div>"
            f"<span class='pct'>{a * 100:.1f}%</span>")


def _table(title, models, sums, key, order=None, labels=None):
    keys = order or sorted({k for s in sums.values() for k in s[key]}, key=str)
    keys = [k for k in keys if any(str(k) in {str(x) for x in s[key]} for s in sums.values())]
    h = [f"<h2>{title}</h2><table><tr><th></th>" + "".join(f"<th>{html.escape(m)}</th>" for m in models) + "<th>n</th></tr>"]
    for k in keys:
        cells, n = [], 0
        for m in models:
            d = sums[m][key].get(k) or sums[m][key].get(str(k))
            n = max(n, d["n"] if d else 0)
            cells.append(f"<td>{_bar(d['acc']) if d else ''}<div class='ci'>"
                         f"{'95% CI ' + str(round(d['ci95'][0] * 100)) + '-' + str(round(d['ci95'][1] * 100)) if d else ''}</div></td>")
        lab = labels.get(k, "") if labels else ""
        h.append(f"<tr><td><b>{html.escape(str(k))}</b><div class='ci'>{html.escape(lab)}</div></td>{''.join(cells)}<td>{n}</td></tr>")
    return "".join(h) + "</table>"


def build_report(results_dir: str, tasks_dir: str) -> dict:
    rd = Path(results_dir)
    files = sorted(p for p in rd.glob("*.scored.jsonl") if not p.name.startswith("mock"))
    if not files:
        files = sorted(rd.glob("*.scored.jsonl"))
    models, data, sums = [], {}, {}
    for f in files:
        m = f.name.replace(".scored.jsonl", "")
        rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()]
        if not rows:
            continue
        models.append(m)
        data[m] = rows
        sums[m] = summarize(rows)
    (rd / "summary.json").write_text(json.dumps(sums, indent=2, default=str), encoding="utf-8")

    rel = os.path.relpath(Path(tasks_dir), rd).replace("\\", "/")
    parts = [f"""<!doctype html><html><head><meta charset='utf-8'><title>Profit &amp; Lens results</title>
<style>
body{{font:15px/1.5 'Segoe UI',system-ui,sans-serif;margin:0;color:#14213d;background:#fafaf7}}
main{{max-width:1180px;margin:auto;padding:28px 18px}} h1{{margin:0 0 4px}} h2{{margin-top:34px}}
table{{border-collapse:collapse;width:100%;background:#fff}} th,td{{border-bottom:1px solid #e3e3dc;padding:8px;text-align:left;vertical-align:top}}
.bar{{display:inline-block;width:120px;height:10px;background:#e8e8e0;margin-right:8px;vertical-align:middle}}
.bar span{{display:block;height:100%;background:#1d5c63}} .pct{{font-variant-numeric:tabular-nums}}
.ci{{color:#6b6b63;font-size:12px}} .kpi{{display:flex;gap:14px;flex-wrap:wrap}} .kpi div{{background:#fff;border:1px solid #e3e3dc;padding:12px 16px;min-width:200px}}
.kpi b{{font-size:22px;display:block}} .fail{{display:grid;grid-template-columns:340px 1fr;gap:16px;background:#fff;border:1px solid #e3e3dc;padding:12px;margin:12px 0}}
.fail img{{width:340px;border:1px solid #ccc}} code{{background:#f0efe8;padding:1px 4px}}
</style></head><body><main><h1>Profit &amp; Lens: model results</h1>
<p>Every score comes from a deterministic checker comparing the model's reply with an answer computed from the document's source record. No model grades another model.</p>"""]
    for m in models:
        s = sums[m]
        parts.append(f"<h2>{html.escape(m)}</h2><div class='kpi'>"
                     f"<div>Overall accuracy<b>{s['overall']['acc'] * 100:.1f}%</b><span class='ci'>n={s['overall']['n']}</span></div>"
                     f"<div>Anomalies caught<b>{s['audit']['caught']}/{s['audit']['anomalies']}</b><span class='ci'>false alarms {s['audit']['false_alarms']}/{s['audit']['clean']}</span></div>"
                     f"<div>Hallucinated an answer<b>{(s['hallucination_rate'] or 0) * 100:.1f}%</b><span class='ci'>of unanswerable questions</span></div>"
                     f"<div>Paired L0 vs L3<b>{(s['ladder']['l0_acc'] or 0) * 100:.0f}% / {(s['ladder']['l3_acc'] or 0) * 100:.0f}%</b><span class='ci'>{s['ladder']['pairs']} same-question pairs</span></div></div>")
    parts.append(_table("Accuracy by capability", models, sums, "by_capability", CAP_ORDER, CAP_DESC))
    parts.append(_table("Accuracy by document family", models, sums, "by_family"))
    parts.append(_table("Accuracy by degradation level (0 clean scan, 3 poor phone photo)", models, sums, "by_level", [0, 1, 2, 3]))

    parts.append("<h2>Failure gallery</h2><p>A random sample of wrong answers, two per capability per model.</p>")
    for m in models:
        rng = random.Random(0)
        for cap in CAP_ORDER:
            wrong = [r for r in data[m] if r["capability"] == cap and not r["correct"]]
            for r in rng.sample(wrong, min(2, len(wrong))):
                parts.append(f"<div class='fail'><a href='{rel}/{r['image']}'><img loading='lazy' src='{rel}/{r['image']}'></a><div>"
                             f"<div class='ci'>{html.escape(m)} | {r['family']} | {cap} | level {r['level']} | {r['id']}</div>"
                             f"<p><b>Q:</b> {html.escape(r['question'])}</p><p><b>Expected:</b> <code>{html.escape(r['answer'])}</code></p>"
                             f"<p><b>Model said:</b> <code>{html.escape((r['response'] or '')[:400])}</code></p></div></div>")
    parts.append("</main></body></html>")
    (rd / "report.html").write_text("".join(parts), encoding="utf-8")
    return sums


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="results")
    ap.add_argument("--tasks", default="tasks")
    a = ap.parse_args()
    print(json.dumps({m: s["overall"] for m, s in build_report(a.results, a.tasks).items()}, indent=2))
