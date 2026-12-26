"""Small OpenAI client for the translation jobs (standard library only; no model runs locally).
Key: OPENAI_API_KEY in the environment or `export OPENAI_API_KEY=...` in ~/.upcloud.env."""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

MODEL = "gpt-6.1-sol"
PRICE_IN, PRICE_OUT = 2.0, 10.0          # USD per 1M tokens (2026-11-16); the Batch API bills half
API = "https://api.openai.com/v1"


def key():
    if os.environ.get("OPENAI_API_KEY"):
        return os.environ["OPENAI_API_KEY"]
    for line in Path("~/.upcloud.env").expanduser().read_text().splitlines():
        if line.startswith("export OPENAI_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("OPENAI_API_KEY not found (environment or ~/.upcloud.env)")


def request(path, body=None, raw=None, headers=None, method=None, timeout=600):
    h = {"Authorization": f"Bearer {key()}"}
    data = raw
    if body is not None:
        data, h["Content-Type"] = json.dumps(body).encode(), "application/json"
    h.update(headers or {})
    req = urllib.request.Request(API + path, data=data, headers=h, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def chat(system, user, max_tokens=16000, model=MODEL):
    """-> (text, cost in USD). Retries on 429 / 5xx / network errors."""
    body = {"model": model, "max_completion_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    for attempt in range(6):
        try:
            out = json.loads(request("/chat/completions", body))
            u = out.get("usage", {})
            cost = (u.get("prompt_tokens", 0) * PRICE_IN + u.get("completion_tokens", 0) * PRICE_OUT) / 1e6
            return (out["choices"][0]["message"].get("content") or "").strip(), cost
        except urllib.error.HTTPError as err:
            last = f"{err.code} {err.read().decode()[:200]}"
            if err.code not in (408, 409, 429) and err.code < 500:
                break
        except Exception as err:
            last = repr(err)
        time.sleep(10 * (attempt + 1))
    return f"[ERROR {last}]", 0.0
