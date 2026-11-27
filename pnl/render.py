"""Render records to PNG and return pixel bounding boxes for every evidence element.

HTML families (invoice, statement, cheque, pnl) go through Jinja + headless Chromium.
Each `data-ev` element's box comes from the live DOM, and a point-sampling test
(document.elementsFromPoint) reports what fraction of the box is covered by the stamp
overlay, so the validator can reject tasks whose evidence is hidden.
The chart family is drawn with matplotlib; boxes come from artist window extents.
"""
from __future__ import annotations

import io
import random
from datetime import date
from decimal import Decimal
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from .indian import format_inr

TPL_DIR = Path(__file__).parent / "templates"
CSS = (TPL_DIR / "base.css").read_text(encoding="utf-8")
STAMP_TEXTS = ["PAID", "RECEIVED", "VERIFIED", "COPY", "DUPLICATE", "ORIGINAL"]


def _dt(d: date, layout: str) -> str:
    return {"classic": d.strftime("%d/%m/%Y"), "modern": d.strftime("%d %b %Y"),
            "ledger": d.strftime("%d-%m-%Y")}[layout]


def _inr(x) -> str:
    return format_inr(x) if x is not None else ""


ENV = Environment(loader=FileSystemLoader(TPL_DIR), undefined=StrictUndefined, autoescape=True)
ENV.filters["dt"] = _dt
ENV.filters["inr"] = _inr


def _context(rec: dict, stamp: dict | None) -> dict:
    ctx = {"r": rec, "p": rec["printed"], "stamp": stamp}
    fam = rec["family"]
    if fam == "statement":
        rows = rec["printed"]["rows"]
        ctx["debits"] = sum((r["debit"] or Decimal(0)) for r in rows)
        ctx["credits"] = sum((r["credit"] or Decimal(0)) for r in rows)
    if fam == "pnl":
        from .records import PL_EXP, PL_LINES
        ctx["income"], ctx["expenses"] = PL_LINES, PL_EXP
    return ctx


def html_for(rec: dict, stamp: dict | None = None) -> str:
    body = ENV.get_template(f"{rec['family']}.html").render(**_context(rec, stamp))
    return (f"<!doctype html><html><head><meta charset='utf-8'><style>{CSS}</style></head>"
            f"<body class='{rec['layout']}'>{body}</body></html>")


def pick_stamp(rec: dict, rng: random.Random, p: float = 0.3) -> dict | None:
    """Decorative stamp placed at a random spot; the validator decides if it hides evidence."""
    if rec["family"] == "chart" or rng.random() >= p:
        return None
    return {"x": rng.randint(80, 700), "y": rng.randint(60, 420), "text": rng.choice(STAMP_TEXTS)}


_BOX_JS = """
() => {
  const doc = document.getElementById('doc').getBoundingClientRect();
  const out = {};
  for (const el of document.querySelectorAll('[data-ev]')) {
    const r = el.getBoundingClientRect();
    let hidden = 0, n = 0;
    for (let i = 1; i <= 5; i++) for (let j = 1; j <= 3; j++) {
      const x = r.left + r.width * i / 6, y = r.top + r.height * j / 4;
      n++;
      const stack = document.elementsFromPoint(x, y);
      if (stack.length && stack[0].closest('[data-stamp]')) hidden++;
    }
    out[el.dataset.ev] = {x: r.left - doc.left, y: r.top - doc.top, w: r.width, h: r.height,
                          text: el.innerText.trim(), occluded: hidden / n};
  }
  return out;
}
"""


class Renderer:
    """Keeps one Chromium instance open across many renders."""

    def __init__(self):
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch()
        self._page = self._browser.new_page(viewport={"width": 1400, "height": 1000}, device_scale_factor=1)

    def close(self):
        self._browser.close()
        self._pw.stop()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    def render(self, rec: dict, stamp: dict | None = None) -> tuple[bytes, dict]:
        if rec["family"] == "chart":
            return render_chart(rec)
        self._page.set_content(html_for(rec, stamp), wait_until="load")
        self._page.evaluate("document.fonts.ready")
        boxes = self._page.evaluate(_BOX_JS)
        png = self._page.locator("#doc").screenshot(type="png")
        return png, boxes


def render_chart(rec: dict) -> tuple[bytes, dict]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    q, rev, mar = rec["quarters"], rec["revenue"], rec["margin"]
    fig, ax = plt.subplots(figsize=(10, 5.6), dpi=110)
    bars = ax.bar(q, rev, color="#2f6db5", width=0.6, label="Revenue (Rs crore)")
    ax.set_ylabel("Revenue (₹ crore)")
    ax.set_title(f"{rec['company']}: Quarterly revenue" + (" and EBITDA margin" if rec["kind"] == "bar_line" else ""))
    ax.spines[["top", "right"]].set_visible(False)
    if rec.get("hard") and not rec["labels"]:  # sparse axis: estimates must interpolate between few ticks
        from matplotlib.ticker import MaxNLocator
        ax.yaxis.set_major_locator(MaxNLocator(3))
    texts = {}
    if rec["labels"]:
        for i, b in enumerate(bars):
            texts[f"rev_{i}"] = ax.text(b.get_x() + b.get_width() / 2, b.get_height(), f"{rev[i]:,.1f}",
                                        ha="center", va="bottom", fontsize=9)
    if rec["kind"] == "bar_line":
        ax2 = ax.twinx()
        ax2.plot(q, mar, color="#d9822b", marker="o", linewidth=2, label="EBITDA margin (%)")
        ax2.set_ylabel("EBITDA margin (%)")
        ax2.set_ylim(0, max(mar) * 1.4)
        ax2.spines[["top"]].set_visible(False)
        if rec["labels"]:
            for i, m in enumerate(mar):
                texts[f"mar_{i}"] = ax2.annotate(f"{m}%", (i, m), textcoords="offset points", xytext=(0, 8),
                                                 ha="center", fontsize=9, color="#9a5410",
                                                 bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="#d9822b", lw=0.8))
    fig.tight_layout()
    fig.canvas.draw()
    h = fig.canvas.get_width_height()[1]
    boxes = {}

    def box(key, artist, text=""):
        e = artist.get_window_extent()
        boxes[key] = {"x": e.x0, "y": h - e.y1, "w": e.width, "h": e.height, "text": text, "occluded": 0.0}

    for i, b in enumerate(bars):
        box(f"bar_{i}", b)
    for i, t in enumerate(ax.get_xticklabels()):
        box(f"q_{i}", t, t.get_text())
    for k, t in texts.items():
        box(k, t, t.get_text())
    box("title", ax.title, ax.get_title())
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue(), boxes
