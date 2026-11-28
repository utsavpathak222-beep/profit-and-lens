"""Run models on the task set and score them with the deterministic checker.

    python -m pnl.evaluate --model gemini-flash --tasks tasks --limit 100
    python -m pnl.evaluate --model replay:gemini-flash     # re-score saved responses, no API calls

Raw responses are appended to results/<model>.jsonl as they arrive, so a run can be
interrupted and resumed, and judges can re-score every response offline.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .check import check
from .questions import PROMPT_SUFFIX

# Friendly name -> (provider, model id). Override ids with env vars if the provider renames them.
MODELS = {
    "gemini-pro": ("vertex", os.environ.get("PNL_GEMINI_PRO", "gemini-3.1-pro-preview")),
    "gemini-flash": ("vertex", os.environ.get("PNL_GEMINI_FLASH", "gemini-3.8-flash")),
    "claude": ("anthropic", os.environ.get("PNL_CLAUDE", "claude-sonnet-5-5")),
    "gpt": ("openai", os.environ.get("PNL_OPENAI", "gpt-5")),
    "local": ("openvino", os.environ.get("PNL_LOCAL", str(Path.home() / "Tools/models/Qwen3-VL-4B-Instruct-int4-ov"))),
    "mock": ("mock", "mock"),
}


def prompt_for(task: dict) -> str:
    return task["question"] + PROMPT_SUFFIX


def load_tasks(tasks_dir: str) -> list[dict]:
    with open(Path(tasks_dir) / "tasks.jsonl", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh]


# ------------------------------------------------------------------ adapters

class Mock:
    """Answers correctly with a fixed probability that falls with degradation level.
    Used to test the harness and the report without spending money."""

    def __init__(self, _id):
        pass

    def __call__(self, task, image: bytes, mime: str) -> str:
        rng = random.Random(task["id"])
        if rng.random() < 0.9 - 0.12 * task["level"]:
            return task["answer"]
        return "not present" if rng.random() < 0.3 else "12345"


class Vertex:
    def __init__(self, model_id):
        from google import genai
        from google.genai import types
        self.types = types
        self.model = model_id
        self.client = genai.Client(vertexai=True, project=os.environ["PNL_GCP_PROJECT"],  # your own billed GCP project; paid calls
                                   location=os.environ.get("PNL_GCP_LOCATION", "global"))

    def __call__(self, task, image, mime):
        t = self.types
        r = self.client.models.generate_content(
            model=self.model,
            contents=[t.Part.from_bytes(data=image, mime_type=mime), prompt_for(task)],
            config=t.GenerateContentConfig(temperature=0, max_output_tokens=16384))
        text = (r.text or "").strip()
        if not text:  # empty candidate (seen on preview models): raise so the caller retries, keeping the reason
            fr = r.candidates[0].finish_reason if r.candidates else getattr(r.prompt_feedback, "block_reason", None)
            raise RuntimeError(f"empty response, finish_reason={fr}")
        u = r.usage_metadata
        return text, {"in": u.prompt_token_count, "out": (u.candidates_token_count or 0) + (u.thoughts_token_count or 0)}


class Anthropic:
    def __init__(self, model_id):
        import anthropic
        self.client, self.model = anthropic.Anthropic(), model_id

    def __call__(self, task, image, mime):
        import base64
        r = self.client.messages.create(model=self.model, max_tokens=512, messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": mime,
                                         "data": base64.b64encode(image).decode()}},
            {"type": "text", "text": prompt_for(task)}]}])
        return "".join(b.text for b in r.content if b.type == "text").strip()


class OpenAI:
    def __init__(self, model_id):
        from openai import OpenAI as C
        self.client, self.model = C(), model_id

    def __call__(self, task, image, mime):
        import base64
        url = f"data:{mime};base64,{base64.b64encode(image).decode()}"
        r = self.client.chat.completions.create(model=self.model, messages=[{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": url}}, {"type": "text", "text": prompt_for(task)}]}])
        return (r.choices[0].message.content or "").strip()


class OpenVINO:
    """Free local baseline: an int4 open-weights vision model on the local GPU via OpenVINO GenAI."""

    def __init__(self, model_dir):
        import openvino_genai as og
        self.pipe = og.VLMPipeline(model_dir, os.environ.get("PNL_LOCAL_DEVICE", "GPU"))
        self.cfg = og.GenerationConfig()
        self.cfg.max_new_tokens = 256
        self.lock = threading.Lock()  # one pipeline, one GPU: calls are serialised

    def __call__(self, task, image, mime):
        import io
        import numpy as np
        import openvino as ov
        from PIL import Image
        arr = np.array(Image.open(io.BytesIO(image)).convert("RGB"), dtype=np.uint8)[None]
        with self.lock:
            out = self.pipe.generate(prompt_for(task), images=[ov.Tensor(arr)], generation_config=self.cfg)
        return str(out.texts[0] if hasattr(out, "texts") else out).strip()


ADAPTERS = {"mock": Mock, "vertex": Vertex, "anthropic": Anthropic, "openai": OpenAI, "openvino": OpenVINO}


# ------------------------------------------------------------------ run

def run(model: str, tasks_dir: str, out_dir: str, limit: int | None, workers: int, sample_seed: int = 0) -> dict:
    replay = model.startswith("replay:")
    name = model.split(":", 1)[1] if replay else model
    out = Path(out_dir) / f"{name}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    tasks = load_tasks(tasks_dir)
    if limit and limit < len(tasks):
        tasks = sorted(random.Random(sample_seed).sample(tasks, limit), key=lambda t: t["id"])
    done = {}
    if out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            if not rec.get("error"):
                done[rec["id"]] = rec

    if not replay:
        provider, model_id = MODELS[name]
        call = ADAPTERS[provider](model_id)
        todo = [t for t in tasks if t["id"] not in done]
        lock = threading.Lock()

        def one(t):
            img = (Path(tasks_dir) / t["image"]).read_bytes()
            mime = "image/png" if t["image"].endswith(".png") else "image/jpeg"
            for attempt in range(5):
                try:
                    t0 = time.time()
                    resp, usage = call(t, img, mime), None
                    if isinstance(resp, tuple):  # adapters may also report token usage
                        resp, usage = resp
                    rec = {"id": t["id"], "model": Path(model_id).name, "response": resp, "secs": round(time.time() - t0, 2)}
                    if usage:
                        rec["tokens"] = usage
                    return rec
                except Exception as e:  # rate limits and transient errors: back off and retry
                    err = f"{type(e).__name__}: {e}"[:300]
                    time.sleep(min(60, 2 ** attempt + random.random()))
            return {"id": t["id"], "model": model_id, "response": None, "error": err}

        with ThreadPoolExecutor(workers) as ex, open(out, "a", encoding="utf-8") as fh:
            futs = [ex.submit(one, t) for t in todo]
            for i, f in enumerate(as_completed(futs), 1):
                rec = f.result()
                with lock:
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    fh.flush()
                if not rec.get("error"):
                    done[rec["id"]] = rec
                print(f"\r{name}: {i}/{len(todo)}", end="", flush=True)
        print()

    scored = []
    for t in tasks:
        rec = done.get(t["id"])
        if rec is None:
            continue
        scored.append({**t, "response": rec["response"], "correct": check(t, rec["response"] or "")})
    acc = sum(s["correct"] for s in scored) / max(len(scored), 1)
    summary = {"model": name, "scored": len(scored), "missing": len(tasks) - len(scored), "accuracy": round(acc, 4)}
    with open(Path(out_dir) / f"{name}.scored.jsonl", "w", encoding="utf-8") as fh:
        for s in scored:
            fh.write(json.dumps(s, ensure_ascii=False) + "\n")
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--tasks", default="tasks")
    ap.add_argument("--out", default="results")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    print(json.dumps(run(a.model, a.tasks, a.out, a.limit, a.workers), indent=2))
