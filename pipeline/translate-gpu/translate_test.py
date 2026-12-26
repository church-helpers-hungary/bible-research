#!/usr/bin/env python3
"""Runs ON THE GPU SERVER: translate the test items into Hungarian with several open models (Ollama).

For each model: pull it, translate every item on its own (pass 1), then ask the same model to check
its translation against the English and return a corrected one (pass 2). Standard library only.
Writes <out>/results.json after every model, so a late failure keeps the earlier models.
Last stage: one very large model (COLIBRI_MODEL) through colibri, which is set up in the background
from the start; the whole script stops starting new work after DEADLINE_S.

Usage:  python3 translate_test.py --items test_items.json --out /data/out [--models a,b,c]
"""
import argparse
import json
import os
import subprocess
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

MODELS = ["gpt-oss:120b", "command-a:111b", "mistral-large:123b"]     # the 20-30B models were dropped: they failed the Workers AI test
API = "http://127.0.0.1:11434"
COLIBRI_MODEL = "deepseek-v4-flash"     # 284B mixture-of-experts, run by github.com/JustVugg/colibri (experts streamed from disk)
COLIBRI_DIR = "/data/colibri"
DEADLINE_S = 8400                        # stop starting new work 2 h 20 min after the script began
PARALLEL = 4          # requests sent to the model at once (the server is started with OLLAMA_NUM_PARALLEL=4)

SYSTEM = (
    "You are a translator of Bible reference texts from English into Hungarian. Rules:\n"
    "1. Translate faithfully and completely: add nothing, leave nothing out, do not explain.\n"
    "2. Use the vocabulary of the Hungarian Protestant Bible (revised Károli, RÚF): the LORD = az ÚR, "
    "Gentiles = pogányok, covenant = szövetség, grace = kegyelem, righteousness = igazság, eunuch = udvari "
    "főember or eunuch, the Exodus = a kivonulás.\n"
    "3. Biblical names: use the Hungarian form. When NAMES are given, use them (in their dictionary form, "
    "with the right case ending). Bible book references in Hungarian style: Gen. 6:8 -> 1Móz 6,8; "
    "Acts 4:36 -> ApCsel 4,36; Ps. 45:2 -> Zsolt 45,2; Rom. 11:6 -> Róm 11,6.\n"
    "4. Transliterated Hebrew or Greek words and pronunciation guides stay as they are.\n"
    "5. Output only the Hungarian text."
)
REVIEW = (
    "You are checking a Hungarian translation of an English Bible reference text. Compare them sentence by "
    "sentence. Fix every error of meaning, every wrong or untranslated word, every wrong biblical name and "
    "every unnatural phrase. Keep what is correct. Output only the corrected Hungarian text, nothing else."
)


def post(path, body, timeout=1800):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def chat(model, system, user):
    t = time.time()
    r = post("/api/chat", {"model": model, "stream": False, "keep_alive": "20m",
                           "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                           "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 6000}})
    return (r.get("message", {}).get("content") or "").strip(), round(time.time() - t, 1), r.get("eval_count", 0)


def colibri_stage(a, items, results, setup, t0):
    """One very large model through colibri's OpenAI-compatible server. Pass 1 for every item first,
    pass 2 only while time remains; nothing new is started after DEADLINE_S."""
    key = f"colibri:{COLIBRI_MODEL}"
    res = {"pull_s": None, "run_s": None, "error": None, "items": []}
    results[key] = res
    coli = f"cd {COLIBRI_DIR}/src && python3 c/coli"
    try:
        while setup.poll() is None and time.time() - t0 < DEADLINE_S - 900:
            time.sleep(20)
        if setup.poll() != 0:
            raise RuntimeError(f"colibri setup not finished (exit {setup.poll()}); see colibri_setup.log")
        res["pull_s"] = round(time.time() - t0)
        subprocess.run(f"{coli} start --background --no-browser", shell=True, check=True, timeout=600)
        status = {}
        while time.time() - t0 < DEADLINE_S - 300:
            status = json.loads(subprocess.run(f"{coli} status --json", shell=True, capture_output=True, text=True).stdout or "{}")
            if status.get("server", {}).get("state") == "ready":
                break
            time.sleep(15)
        server = status.get("server", {})
        if server.get("state") != "ready":
            raise RuntimeError(f"colibri server not ready: {server.get('state')}")
        base, model = server["urls"]["openai_base_url"], server["model_id"]
        print(f"[{time.strftime('%H:%M:%S')}] {key}: server ready as {model} at {base}", flush=True)

        def ask(system, user):
            t = time.time()
            req = urllib.request.Request(base + "/chat/completions", headers={"Content-Type": "application/json"},
                                         data=json.dumps({"model": model, "temperature": 0, "max_tokens": 3000, "messages": [
                                             {"role": "system", "content": system}, {"role": "user", "content": user}]}).encode())
            with urllib.request.urlopen(req, timeout=1500) as r:
                body = json.load(r)
            return (body["choices"][0]["message"].get("content") or "").strip(), round(time.time() - t, 1), body.get("usage", {}).get("completion_tokens", 0)

        t = time.time()
        for it in sorted(items, key=lambda i: len(i["text"])):            # short texts first: most items before the deadline
            if time.time() - t0 > DEADLINE_S:
                break
            names = "; ".join(f"{en} = {hu}" for en, hu in it["names"].items())
            head = "NAMES: " + names + "\n" if names else ""
            about = f"(This text describes: {it['about']}.)\n" if it["about"] else ""
            hu1, s1, tok1 = ask(SYSTEM, f"{about}{head}TEXT ({it['kind']}):\n{it['text']}")
            res["items"].append({"n": it["n"], "pass1": hu1, "pass2": None, "s1": s1, "s2": None, "tok1": tok1, "tok2": 0, "head": head})
            print(f"  {key} {it['n']:>2} {s1:>6}s  {hu1[:80]!r}", flush=True)
            json.dump(results, open(f"{a.out}/results.json", "w"), ensure_ascii=False, indent=1)
        by_n = {it["n"]: it for it in items}
        for r in res["items"]:
            if time.time() - t0 > DEADLINE_S:
                break
            r["pass2"], r["s2"], r["tok2"] = ask(REVIEW, f"{r['head']}ENGLISH:\n{by_n[r['n']]['text']}\n\nHUNGARIAN:\n{r['pass1']}")
        res["run_s"] = round(time.time() - t)
        status = json.loads(subprocess.run(f"{coli} status --json", shell=True, capture_output=True, text=True).stdout or "{}")
        res["tokens_per_second"] = status.get("server", {}).get("tokens_per_second")
    except Exception as err:
        res["error"] = repr(err)
        print(f"[{time.strftime('%H:%M:%S')}] {key}: FAILED {err!r}", flush=True)
    subprocess.run(f"{coli} logs -n 60 > {a.out}/colibri_serve.log 2>&1; {coli} logs --install > {a.out}/colibri_install.log 2>&1", shell=True)
    json.dump(results, open(f"{a.out}/results.json", "w"), ensure_ascii=False, indent=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--items", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--models", default=",".join(MODELS))
    a = ap.parse_args()
    items = json.load(open(a.items))
    results = {}
    models = a.models.split(",")
    t0 = time.time()
    # colibri: clone, build and download its model in the background while the Ollama models run
    os.makedirs(COLIBRI_DIR, exist_ok=True)
    setup = subprocess.Popen(
        f"git clone --depth 1 https://github.com/JustVugg/colibri {COLIBRI_DIR}/src && cd {COLIBRI_DIR}/src && "
        f"python3 c/setup_hw.py --json > {a.out}/colibri_hw.json; "
        f"python3 c/coli setup --yes --model {COLIBRI_MODEL} --no-start --dir {COLIBRI_DIR}/models",
        shell=True, stdout=open(f"{a.out}/colibri_setup.log", "w"), stderr=subprocess.STDOUT)

    def pull(model):
        t = time.time()
        post("/api/pull", {"model": model, "stream": False}, timeout=7200)
        return round(time.time() - t)

    def one(model, it):
        names = "; ".join(f"{en} = {hu}" for en, hu in it["names"].items())
        head = "NAMES: " + names + "\n" if names else ""
        about = f"(This text describes: {it['about']}.)\n" if it["about"] else ""
        hu1, s1, tok1 = chat(model, SYSTEM, f"{about}{head}TEXT ({it['kind']}):\n{it['text']}")
        hu2, s2, tok2 = chat(model, REVIEW, f"{head}ENGLISH:\n{it['text']}\n\nHUNGARIAN:\n{hu1}")
        print(f"  {model} {it['n']:>2} {s1:>6}s {s2:>6}s  {hu1[:80]!r}", flush=True)
        return {"n": it["n"], "pass1": hu1, "pass2": hu2, "s1": s1, "s2": s2, "tok1": tok1, "tok2": tok2}

    # all downloads start at once (network and CPU work in parallel with the GPU work of earlier models)
    pool = ThreadPoolExecutor(len(models))
    pulls = {m: pool.submit(pull, m) for m in models}
    for model in models:
        res = {"pull_s": None, "run_s": None, "error": None, "items": []}
        results[model] = res
        try:
            res["pull_s"] = pulls[model].result()
            print(f"[{time.strftime('%H:%M:%S')}] {model}: download finished ({res['pull_s']} s after start)", flush=True)
            t = time.time()
            with ThreadPoolExecutor(PARALLEL) as ex:
                res["items"] = list(ex.map(lambda it: one(model, it), items))
            res["run_s"] = round(time.time() - t)
            post("/api/generate", {"model": model, "keep_alive": 0})          # free the GPU memory
        except Exception as err:                                              # keep going with the next model
            res["error"] = repr(err)
            print(f"[{time.strftime('%H:%M:%S')}] {model}: FAILED {err!r}", flush=True)
        json.dump(results, open(f"{a.out}/results.json", "w"), ensure_ascii=False, indent=1)
    colibri_stage(a, items, results, setup, t0)
    print("all models done", flush=True)


if __name__ == "__main__":
    main()
