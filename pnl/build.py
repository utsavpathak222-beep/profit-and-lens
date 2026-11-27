"""Generate the task set: record -> render -> degrade -> questions -> validate -> write.

    python -m pnl.build --per-family 120 --out tasks --workers 6

Output
  tasks/images/*.png|jpg   one image per (record, degradation level)
  tasks/tasks.jsonl        validated tasks
  tasks/rejected.jsonl     tasks dropped by validation, with the reason
  tasks/manifest.json      config, counts and a content hash for determinism checks
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import time
from collections import Counter
from multiprocessing import get_context
from pathlib import Path

FAMILIES = ["invoice", "statement", "cheque", "pnl", "chart"]


def _levels_for(seed: int, ladder_every: int) -> tuple[list[int], bool]:
    """Most records get one level (seed % 4, so levels stay balanced). Every Nth record is a
    'ladder': the same questions on the same document at all four levels, for paired robustness."""
    if ladder_every and seed % ladder_every == 0:
        return [0, 1, 2, 3], True
    return [seed % 4], False


def _work(args):
    jobs, out_dir, ladder_every, ocr, threads = args
    os.environ["PNL_OCR_THREADS"] = str(threads)
    from .check import check
    from .degrade import degrade
    from .questions import questions_for
    from .records import make_record
    from .render import Renderer, pick_stamp
    from .validate import check_evidence, decode, ocr_tokens

    img_dir = Path(out_dir) / "images"
    kept, rejected = [], []
    with Renderer() as R:
        for family, seed in jobs:
            rec = make_record(family, seed)
            stamp = pick_stamp(rec, random.Random(f"stamp:{family}:{seed}"))
            png, boxes = R.render(rec, stamp)
            qs = questions_for(rec)
            levels, ladder = _levels_for(seed, ladder_every)
            for level in levels:
                raw, bx = degrade(png, boxes, level, f"{family}:{seed}")
                ext = "png" if level == 0 else "jpg"
                name = f"{family}_{seed:05d}_L{level}.{ext}"
                img = decode(raw)
                tokens = ocr_tokens(img) if ocr else None
                wrote = False
                for qi, q in enumerate(qs):
                    t = {"id": f"{family}-{seed:05d}-L{level}-q{qi}", "family": family, "level": level,
                         "image": f"images/{name}", "ladder": ladder, "seed": seed, "layout": rec["layout"],
                         "bilingual": rec["bilingual"], "hard": rec["hard"], "stamp": bool(stamp),
                         "anomaly": rec["anomaly"]["type"] if rec.get("anomaly") else None, **q}
                    assert check(t, t["answer"]), f"reference answer fails its own checker: {t['id']}"
                    ok, why = check_evidence(t, bx, img, tokens)
                    if ok:
                        kept.append(t)
                        if not wrote:
                            (img_dir / name).write_bytes(raw)
                            wrote = True
                    else:
                        rejected.append({"id": t["id"], "capability": t["capability"], "level": level, "reason": why})
    return kept, rejected


def build(per_family: int, out: str, workers: int, ladder_every: int, ocr: bool, start: int = 0) -> dict:
    out_dir = Path(out)
    (out_dir / "images").mkdir(parents=True, exist_ok=True)
    for f in (out_dir / "images").glob("*"):
        f.unlink()
    jobs = [(f, s) for f in FAMILIES for s in range(start, start + per_family)]
    chunks = [jobs[i::workers] for i in range(workers)]
    # finer chunks keep all workers busy to the end
    chunks = [c[i:i + 8] for c in chunks for i in range(0, len(c), 8)]
    t0 = time.time()
    kept, rejected = [], []
    with get_context("spawn").Pool(workers) as pool:
        for i, (k, r) in enumerate(pool.imap_unordered(_work, [(c, str(out_dir), ladder_every, ocr, max(1, (os.cpu_count() or 2) // workers)) for c in chunks])):
            kept += k
            rejected += r
            print(f"\r{i + 1}/{len(chunks)} chunks, {len(kept)} kept, {len(rejected)} rejected", end="", flush=True)
    print()
    kept.sort(key=lambda t: t["id"])
    rejected.sort(key=lambda t: t["id"])
    with open(out_dir / "tasks.jsonl", "w", encoding="utf-8") as fh:
        for t in kept:
            fh.write(json.dumps(t, ensure_ascii=False) + "\n")
    with open(out_dir / "rejected.jsonl", "w", encoding="utf-8") as fh:
        for t in rejected:
            fh.write(json.dumps(t, ensure_ascii=False) + "\n")
    h = hashlib.sha256()
    for t in kept:
        h.update(json.dumps(t, sort_keys=True).encode())
    manifest = {
        "per_family": per_family, "start_seed": start, "ladder_every": ladder_every, "ocr_validation": ocr,
        "tasks": len(kept), "rejected": len(rejected), "images": len(list((out_dir / "images").glob("*"))),
        "by_family": Counter(t["family"] for t in kept), "by_capability": Counter(t["capability"] for t in kept),
        "by_level": Counter(str(t["level"]) for t in kept),
        "reject_reasons": Counter(r["reason"].split(":")[0] for r in rejected),
        "reject_by_level": Counter(str(r["level"]) for r in rejected),
        "tasks_sha256": h.hexdigest(), "seconds": round(time.time() - t0),
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-family", type=int, default=120)
    ap.add_argument("--out", default="tasks")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--ladder-every", type=int, default=10)
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--no-ocr", action="store_true", help="skip OCR legibility (fast smoke runs only)")
    a = ap.parse_args()
    m = build(a.per_family, a.out, a.workers, a.ladder_every, not a.no_ocr, a.start)
    print(json.dumps(m, indent=2))
