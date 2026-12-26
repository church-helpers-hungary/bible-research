#!/usr/bin/env python3
"""Embed the titles of named passages and section headings (vectorizer step V1, index A).

Texts:
  curated  - every Hungarian and English name in pipeline/graph/out/named_passages.json, one vector per name
  heading  - every section heading of RK2011 / RUF / EFO / BSB as "<book>: <title>"; titles that
             occur in more than 5 books ("Bevezetés", "Köszöntés") are left out

Embedding runs on Cloudflare Workers AI (@cf/baai/bge-m3, the model the search uses) - never on
this machine. The token is read from ~/.upcloud.env. Resumable: finished texts are cached in
pipeline/graph/out/title_cache.npz and are not sent again.

Writes pipeline/graph/out/title_items.json (one record per vector) and pipeline/graph/out/title_vectors.npy
(float32, unit length, same order).

Usage:  python3 pipeline/graph/embed_items.py [--test]
  --test  also embeds a few sample questions and prints the best title matches
"""
import json
import sqlite3
import sys
import time
import urllib.request
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
DB = HERE.parent / "v2db/out/bible_v2_plan.sqlite"
CACHE = OUT / "title_cache.npz"
MODEL = "@cf/baai/bge-m3"
BATCH = 50
HEADINGS = {"rk2011": "hu", "ruf": "hu", "efo": "hu", "bsb": "en"}
GENERIC_BOOKS = 5

TEST_QUERIES = [
    "Jézus hegyi beszéde", "a tékozló fiú", "Miatyánk", "Tízparancsolat", "szeretethimnusz",
    "amikor megállt a nap", "Dávid és Góliát", "az irgalmas szamaritánus", "pünkösd", "a jó pásztor",
    "the Sermon on the Mount", "the prodigal son", "armor of God", "valley of dry bones",
    "Mit mond a Biblia a szorongásról?", "Ki volt Dávid apja?",
]


def token():
    for line in Path("~/.upcloud.env").expanduser().read_text().splitlines():
        if line.startswith("export CLOUDFLARE_API_TOKEN="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("CLOUDFLARE_API_TOKEN not found in ~/.upcloud.env")


def http_json(url, data=None, headers=None):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


class Embedder:
    def __init__(self):
        self.cache = {}
        if CACHE.exists():
            z = np.load(CACHE, allow_pickle=False)
            self.cache = dict(zip(z["texts"].tolist(), z["vectors"]))
        self.url = None

    def save(self):
        texts = list(self.cache)
        np.savez(CACHE, texts=np.array(texts), vectors=np.stack([self.cache[t] for t in texts]))

    def embed(self, texts):
        todo = [t for t in dict.fromkeys(texts) if t not in self.cache]
        if todo:
            auth = {"Authorization": f"Bearer {token()}"}
            if not self.url:
                account = http_json("https://api.cloudflare.com/client/v4/accounts", headers=auth)["result"][0]["id"]
                self.url = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{MODEL}"
            for i in range(0, len(todo), BATCH):
                batch = todo[i:i + BATCH]
                for attempt in range(4):
                    try:
                        body = http_json(self.url, {"text": batch}, auth)
                        if body.get("success"):
                            break
                        err = body.get("errors")
                    except Exception as e:          # network or 5xx: wait and retry
                        err = e
                    time.sleep(2 * (attempt + 1))
                else:
                    self.save()
                    sys.exit(f"Workers AI failed after retries: {err}")
                for t, v in zip(batch, body["result"]["data"]):
                    v = np.asarray(v, dtype=np.float32)
                    self.cache[t] = v / np.linalg.norm(v)
                if (i // BATCH) % 20 == 19:
                    self.save()
                    print(f"  {i + len(batch):>6} / {len(todo)}")
            self.save()
        print(f"embedded {len(todo)} new texts on Workers AI ({len(texts) - len(todo)} from cache)")
        return np.stack([self.cache[t] for t in texts])


def build_items():
    items = []
    for p in json.loads((OUT / "named_passages.json").read_text()):
        for lang, names in (("hu", p["names_hu"]), ("en", p["names_en"])):
            for n in dict.fromkeys(v for n in names for v in (n, n.lower())):   # also as typed: lower case
                items.append({"kind": "curated", "id": p["id"], "text": n, "lang": lang,
                              "label": p["names_hu"][0], "ranges": [[r["start"], r["end"]] for r in p["ranges"]]})
    db = sqlite3.connect(DB)
    book_names = {r[0]: {"hu": r[1], "en": r[2]} for r in db.execute("SELECT osis, name_hu, name_en FROM books")}
    rows = db.execute("SELECT translation_id, osis_start, osis_end, title FROM headings "
                      "WHERE translation_id IN (%s)" % ",".join("?" * len(HEADINGS)), list(HEADINGS)).fetchall()
    rows = [(tr, s, e, " ".join((title or "").split())) for tr, s, e, title in rows]
    books_of = defaultdict(set)
    for tr, s, e, title in rows:
        books_of[(tr, title.lower())].add(s.split(".")[0])
    skipped = 0
    for tr, s, e, title in rows:
        if not title or len(books_of[(tr, title.lower())]) > GENERIC_BOOKS:
            skipped += 1
            continue
        lang = HEADINGS[tr]
        items.append({"kind": "heading", "id": f"{tr}:{s}", "text": f"{book_names[s.split('.')[0]][lang]}: {title}",
                      "lang": lang, "translation": tr, "label": title, "ranges": [[s, e]]})
    print(f"{sum(i['kind'] == 'curated' for i in items)} curated names, "
          f"{sum(i['kind'] == 'heading' for i in items)} headings ({skipped} generic or empty left out)")
    return items


def main():
    items = build_items()
    emb = Embedder()
    vecs = emb.embed([i["text"] for i in items])
    (OUT / "title_items.json").write_text(json.dumps(items, ensure_ascii=False))
    np.save(OUT / "title_vectors.npy", vecs)
    print(f"written {len(items)} vectors x {vecs.shape[1]} -> pipeline/graph/out/title_vectors.npy")

    if "--test" in sys.argv:
        q = emb.embed(TEST_QUERIES)
        cur = np.array([i["kind"] == "curated" for i in items])
        for text, v in zip(TEST_QUERIES, q):
            sims = vecs @ v
            print(f"\n{text}")
            for name, mask in (("curated", cur), ("heading", ~cur)):
                idx = np.where(mask)[0]
                top = idx[np.argsort(-sims[idx])[:3]]
                print(f"  {name:<8}" + " | ".join(
                    f"{sims[k]:.2f} {items[k]['text'][:38]} ({items[k]['ranges'][0][0]})" for k in top))


if __name__ == "__main__":
    main()
