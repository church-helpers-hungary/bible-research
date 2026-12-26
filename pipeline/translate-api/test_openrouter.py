#!/usr/bin/env python3
"""Translate the 36 test texts (pipeline/translate-gpu/test_items.json) into Hungarian with API models through
OpenRouter - one key for every provider. Same prompts and two passes (translate, then self-review)
as the UpCloud open-model test, so the results compare directly. No local model; API calls only.

Key: OPENROUTER_API_KEY in the environment or as `export OPENROUTER_API_KEY=...` in ~/.upcloud.env.
Writes pipeline/translate-api/output/results.json (model -> items) and prints the cost OpenRouter reports.

Usage:  python3 pipeline/translate-api/test_openrouter.py [--models a,b,c] [--one-pass] [--items FILE] [--out NAME]
"""
import argparse
import importlib.util
import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
MODELS = ["google/gemini-3.1-pro-preview", "google/gemini-3.8-flash", "openai/gpt-6.1-sol",
          "anthropic/claude-sonnet-5.5", "deepseek/deepseek-v4.1-flash"]

# the prompts of the open-model test, so both tests use the same instructions
spec = importlib.util.spec_from_file_location("gpu_test", ROOT / "translate-gpu" / "translate_test.py")
gpu_test = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gpu_test)
SYSTEM, REVIEW = gpu_test.SYSTEM, gpu_test.REVIEW


def key():
    if os.environ.get("OPENROUTER_API_KEY"):
        return os.environ["OPENROUTER_API_KEY"]
    for line in Path("~/.upcloud.env").expanduser().read_text().splitlines():
        if line.startswith("export OPENROUTER_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("OPENROUTER_API_KEY not found (environment or ~/.upcloud.env)")


def chat(model, system, user, auth):
    body = {"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": 16000, "usage": {"include": True}}
    req = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {auth}",
                                          "X-Title": "bible-translation-test"})
    for attempt in range(6):
        try:
            t = time.time()
            with urllib.request.urlopen(req, timeout=300) as r:
                out = json.load(r)
            text = (out["choices"][0]["message"].get("content") or "").strip()
            if not text:                              # e.g. reasoning used up max_tokens: say why
                text = f"[ERROR empty answer, finish_reason={out['choices'][0].get('finish_reason')}]"
            return text, round(time.time() - t, 1), (out.get("usage") or {}).get("cost", 0) or 0
        except Exception as err:                      # 429 / 5xx / network: wait and retry
            last = err
            time.sleep(15 * (attempt + 1))
    return f"[ERROR {last!r}]", 0, 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default=",".join(MODELS))
    ap.add_argument("--one-pass", action="store_true")
    ap.add_argument("--items", default=str(ROOT / "translate-gpu" / "test_items.json"))
    ap.add_argument("--out", default="results.json")
    a = ap.parse_args()
    auth = key()
    items = json.load(open(a.items))
    out_dir = HERE / "output"
    out_dir.mkdir(exist_ok=True)
    path = out_dir / a.out
    results = json.loads(path.read_text()) if path.exists() else {}

    def bad(r):
        return not r or r["pass1"].startswith("[ERROR") or (not a.one_pass and (r["pass2"] or "[ERROR").startswith("[ERROR"))

    def one(model, it):
        done = {r["n"]: r for r in results.get(model, {}).get("items", [])}.get(it["n"])
        if not bad(done):                                  # a rerun redoes only failed or empty items
            return dict(done, cost=0)
        names = "; ".join(f"{en} = {hu}" for en, hu in it["names"].items())
        head = "NAMES: " + names + "\n" if names else ""
        about = f"(This text describes: {it['about']}.)\n" if it["about"] else ""
        hu1, s1, c1 = chat(model, SYSTEM, f"{about}{head}TEXT ({it['kind']}):\n{it['text']}", auth)
        hu2, s2, c2 = (None, 0, 0) if a.one_pass else chat(
            model, REVIEW, f"{head}ENGLISH:\n{it['text']}\n\nHUNGARIAN:\n{hu1}", auth)
        return {"n": it["n"], "pass1": hu1, "pass2": hu2, "s1": s1, "s2": s2, "cost": c1 + c2}

    total = 0.0
    for model in a.models.split(","):
        t = time.time()
        with ThreadPoolExecutor(3) as ex:
            got = list(ex.map(lambda it: one(model, it), items))
        before = {r["n"]: r.get("cost", 0) for r in results.get(model, {}).get("items", [])}
        cost = sum(g["cost"] for g in got)
        for g in got:                                      # keep the cost of items done in an earlier run
            g["cost"] = g["cost"] or before.get(g["n"], 0)
        total += cost
        errors = sum(1 for g in got if bad(g))
        results[model] = {"items": got, "run_s": round(time.time() - t),
                          "cost_usd": round(sum(g["cost"] for g in got), 4), "errors": errors}
        path.write_text(json.dumps(results, ensure_ascii=False, indent=1))
        print(f"{model:<36} {round(time.time() - t):>4} s  ${cost:.4f}  errors {errors}", flush=True)
    print(f"total ${total:.4f} -> {path}")


if __name__ == "__main__":
    main()
