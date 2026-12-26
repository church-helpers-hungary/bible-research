#!/usr/bin/env python3
"""Step 2 of the Hungarian gloss job: send the evidence batches to Gemini over HTTP.

This calls Google's hosted model; nothing runs on this machine. It needs a key from Google AI
Studio (free tier or pay-as-you-go) - the Antigravity subscription does not cover this API:

    export GEMINI_API_KEY=...            # from https://aistudio.google.com/apikey
    python3 pipeline/glosses/run_gemini.py --list-models
    python3 pipeline/glosses/run_gemini.py --model <id from the list> --set pilot
    python3 pipeline/glosses/run_gemini.py --model <id from the list> --set full

Each batch file in pipeline/glosses/work/batches/ becomes one request: pipeline/glosses/prompt.md + the batch text.
The answer is saved as pipeline/glosses/work/out/<batch>.json. Batches that already have an answer are
skipped, so the script can be stopped and started again. Token usage is added up in
pipeline/glosses/work/out/_usage.json - that is the real cost basis.

No key? The same batch files can be worked through inside an Antigravity session instead; see
pipeline/glosses/README.md.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
BATCHES = HERE / "work" / "batches"
OUT = HERE / "work" / "out"
API = "https://generativelanguage.googleapis.com/v1beta"


def http(method: str, url: str, key: str, body: dict | None = None, timeout: int = 180) -> dict:
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"x-goog-api-key": key, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def expected_ids(batch_text: str) -> list[str]:
    return re.findall(r"^### ([GH]\d+) \|", batch_text, flags=re.M)


def parse_answer(text: str, ids: list[str]) -> list[dict]:
    """The model's JSON array, checked against the entries that were asked. Raises ValueError if unusable."""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-z]*\n|\n```$", "", text)
    data = json.loads(text)
    if not isinstance(data, list):
        raise ValueError("answer is not a JSON array")
    got = {d.get("strong"): d for d in data if isinstance(d, dict)}
    missing = [i for i in ids if i not in got]
    if missing:
        raise ValueError(f"{len(missing)} entries missing, e.g. {missing[:3]}")
    out = []
    for i in ids:
        d = got[i]
        hw = d.get("headwords")
        if not (isinstance(hw, list) and 1 <= len(hw) <= 4 and all(isinstance(h, str) and h.strip() for h in hw)):
            raise ValueError(f"{i}: headwords must be a list of 1-4 strings")
        out.append({"strong": i, "headwords": [h.strip() for h in hw],
                    "kind": d.get("kind") if d.get("kind") in ("word", "function", "name") else "word",
                    "uncertain": bool(d.get("uncertain")), "note": str(d.get("note") or "")})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default=os.environ.get("GEMINI_MODEL"), help="model id, as printed by --list-models")
    ap.add_argument("--set", choices=["pilot", "full"], default="pilot")
    ap.add_argument("--rpm", type=float, default=8, help="requests per minute (free-tier limits are low)")
    ap.add_argument("--limit", type=int, default=0, help="stop after this many batches")
    ap.add_argument("--attempts", type=int, default=4)
    ap.add_argument("--out", default=None, help="output folder name under pipeline/glosses/work/ (default: out). "
                                                "Use a different one per model when comparing models.")
    ap.add_argument("--list-models", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="print the first request and exit; sends nothing")
    args = ap.parse_args()

    key = os.environ.get("GEMINI_API_KEY", "")
    prompt = (HERE / "prompt.md").read_text(encoding="utf-8")
    batches = sorted(BATCHES.glob(f"{args.set}_*.txt"))
    if not batches:
        sys.exit("No batch files. Run  python3 pipeline/glosses/prepare_evidence.py  first.")

    if args.dry_run:
        print(prompt + "\n" + batches[0].read_text(encoding="utf-8"))
        print(f"\n[{len(batches)} batches in set '{args.set}'; nothing was sent]")
        return
    if not key:
        sys.exit("GEMINI_API_KEY is not set. Create one in Google AI Studio, or use the Antigravity "
                 "route described in pipeline/glosses/README.md.")
    if args.list_models:
        for m in http("GET", f"{API}/models?pageSize=200", key).get("models", []):
            if "generateContent" in m.get("supportedGenerationMethods", []):
                print(m["name"].removeprefix("models/"), "-", m.get("displayName", ""))
        return
    if not args.model:
        sys.exit("Give --model (or set GEMINI_MODEL). Run with --list-models to see the ids your key can use.")

    out_dir = HERE / "work" / (args.out or "out")
    out_dir.mkdir(parents=True, exist_ok=True)
    usage_file = out_dir / "_usage.json"
    usage = json.loads(usage_file.read_text()) if usage_file.exists() else {}
    usage.setdefault("model", args.model)
    for k in ("requests", "promptTokenCount", "candidatesTokenCount", "thoughtsTokenCount", "totalTokenCount"):
        usage.setdefault(k, 0)

    done = failed = 0
    for path in batches:
        target = out_dir / f"{path.stem}.json"
        if target.exists():
            continue
        if args.limit and done >= args.limit:
            break
        text = path.read_text(encoding="utf-8")
        ids = expected_ids(text)
        body = {"contents": [{"role": "user", "parts": [{"text": prompt + "\n" + text}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}}
        started = time.time()
        for attempt in range(1, args.attempts + 1):
            try:
                resp = http("POST", f"{API}/models/{args.model}:generateContent", key, body)
                answer = "".join(p.get("text", "") for p in resp["candidates"][0]["content"]["parts"])
                rows = parse_answer(answer, ids)
                target.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
                um = resp.get("usageMetadata", {})
                usage["requests"] += 1
                for k in ("promptTokenCount", "candidatesTokenCount", "thoughtsTokenCount", "totalTokenCount"):
                    usage[k] += um.get(k, 0)
                usage_file.write_text(json.dumps(usage, indent=1))
                done += 1
                print(f"{path.stem}: {len(rows)} entries  (in {um.get('promptTokenCount', '?')}, "
                      f"out {um.get('candidatesTokenCount', '?')}, thinking {um.get('thoughtsTokenCount', 0)})", flush=True)
                break
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "replace")[:300]
                if e.code in (400, 401, 403, 404):           # wrong key / model / request: retrying cannot help
                    sys.exit(f"{path.stem}: HTTP {e.code} - {detail}")
                print(f"{path.stem}: HTTP {e.code} (attempt {attempt}/{args.attempts}) {detail[:120]}", flush=True)
                time.sleep(20 * attempt)
            except (urllib.error.URLError, TimeoutError, KeyError, IndexError, ValueError) as e:
                print(f"{path.stem}: {type(e).__name__}: {e} (attempt {attempt}/{args.attempts})", flush=True)
                time.sleep(5 * attempt)
        else:
            failed += 1
            print(f"{path.stem}: FAILED after {args.attempts} attempts - left without an answer, re-run to retry", flush=True)
        time.sleep(max(0.0, 60.0 / args.rpm - (time.time() - started)))

    left = sum(1 for p in batches if not (out_dir / f"{p.stem}.json").exists())
    print(f"\nthis run: {done} batches answered, {failed} failed | still without an answer: {left} of {len(batches)}")
    print(f"tokens so far: {json.dumps({k: v for k, v in usage.items() if k != 'model'})}")


if __name__ == "__main__":
    main()
