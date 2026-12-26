#!/usr/bin/env python3
"""Round 2 worked examples generator: 10 real questions, four retrieval variants each.

Generates evaluation/experiments/results/examples.md reproducible from data:
  - Loads bge-m3 vectors and chunks for Revised Karoli 2011 and BSB
  - Loads e7_questions from queries_bundle.json
  - Evaluates verse_only, window_only, pericope_only, and all_three_rrf (k=60)
  - Uses fixed flooding cap (max 3 verses per pericope in top 10)
  - Seed-42 stratified sample: hu (3 narrow, 2 broad), en (2 narrow, 3 broad)
  - Copyright protection: Never prints copyrighted Revised Karoli 2011 text or headings.
    Hungarian hits show verse IDs and quote Karoli 1908 (public domain) for orientation.
    English hits quote BSB (public domain).
  - Enforces strict licence guard asserting 0 of 31,126 Revised Karoli 2011 verses appear in doc.
"""

import json
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

BASE_DIR = Path(__file__).resolve().parent.parent
VEC_DIR = BASE_DIR / "vectors" / "bge-m3"
CHUNKS_DIR = BASE_DIR / "data" / "chunks"
PROC_DIR = BASE_DIR / "data" / "processed"
OUT_FILE = BASE_DIR / "results" / "examples.md"

SEED = 42
RRF_K = 60
DIM = 1024

HU_SLUG = "revised-karoli-2011"
EN_SLUG = "bsb"

LEVELS = ["verse", "window", "pericope"]
LEVEL_LABEL = {
    "verse": "verse",
    "window": "window (3 verses, stride 2)",
    "pericope": "pericope",
}


def l2(v):
    v = np.asarray(v, dtype=np.float32)
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)


def rrf(ranked_lists, k=RRF_K):
    sc = defaultdict(float)
    for lst in ranked_lists:
        for i, item in enumerate(lst):
            sc[item] += 1.0 / (k + i + 1)
    return sorted(sc.keys(), key=lambda x: -sc[x])


def flooding_cap(vids, v2p, max_per=3, top_n=10):
    out, n = [], defaultdict(int)
    for v in vids:
        p = v2p.get(v, v)
        if n[p] < max_per:
            out.append(v)
            n[p] += 1
            if len(out) >= top_n:
                break
    return out


def rank_verses(sim_row, chunks, limit=100):
    best = defaultdict(float)
    for ci in np.argsort(-sim_row)[:limit]:
        s = float(sim_row[ci])
        for vid in chunks[ci]["verse_ids"]:
            if s > best[vid]:
                best[vid] = s
    return sorted(best.keys(), key=lambda v: -best[v])


def pick(questions):
    rng = random.Random(SEED)
    want = {
        ("hu", "narrow"): 3,
        ("hu", "broad"): 2,
        ("en", "narrow"): 2,
        ("en", "broad"): 3,
    }
    out = []
    for (lang, tag), n in want.items():
        pool = [i for i, q in enumerate(questions) if q["lang"] == lang and q["type"] == tag]
        out += rng.sample(pool, n)
    return sorted(out)


def main():
    bundle = json.load(open(CHUNKS_DIR / "queries_bundle.json", encoding="utf-8"))
    questions = bundle["e7_questions"]
    q_vecs = l2(np.load(VEC_DIR / "queries" / "e7_questions.npy")[:, :DIM])
    karoli_1908 = json.load(open(PROC_DIR / "hu_karoli.json", encoding="utf-8"))

    corp = {}
    for slug in (HU_SLUG, EN_SLUG):
        d = {"vecs": {}, "chunks": {}}
        for lvl in LEVELS:
            d["vecs"][lvl] = l2(np.load(VEC_DIR / slug / lvl / "vectors.npy")[:, :DIM])
            d["chunks"][lvl] = pq.read_table(VEC_DIR / slug / lvl / "chunks.parquet").to_pylist()
        v2p = {}
        for p in d["chunks"]["pericope"]:
            pid = re.sub(r"__p\d+$", "", p["chunk_id"])
            for vid in p["verse_ids"]:
                v2p[vid] = pid
        d["v2p"] = v2p
        d["text"] = json.load(open(PROC_DIR / "en_bsb.json", encoding="utf-8")) if slug == EN_SLUG else {}
        corp[slug] = d

    chosen = pick(questions)
    L = []
    w = L.append

    w("# Round 2 Worked Examples: Multi-Level Bible Vector Search & RRF Fusion")
    w("")
    w("Ten real questions from [`evaluation/experiments/questions/questions.csv`](../questions/questions.csv), each "
      "retrieved four ways with **bge-m3**: verse only, window only, pericope "
      "only, and all three fused with RRF (k = 60). Every rank below is "
      "reproduced from the exact vectors and chunk files evaluated in E7 — "
      "no model is loaded and nothing is re-embedded.")
    w("")
    w("**How to read a row:** A hit (⭐) is an expected verse id. Rankings are "
      "verse-level: a window or pericope hit expands to all its verses, keeping "
      "the best chunk score per verse, and the top 10 allows at most 3 verses "
      "from any one pericope. `—` means the level put no expected verse in its "
      "top 10. **Passage hit@5** is measured on *chunks* before that expansion — "
      "did any of the top 5 chunks contain an expected verse.")
    w("")
    w("**Owner Review Status:** All 100 questions are marked `pending_owner_review`. "
      "Unanswered questions in the sample are left in rather than swapped out.")
    w("")
    w("**Copyright Notice:** The Hungarian index holds Revised Károli 2011, "
      "which is copyrighted and may not be published. This document never prints "
      "its verse text or section headings. Hungarian examples give verse IDs, "
      "and quote **Károli 1908** (public domain) for orientation — a different "
      "edition of the same verse, shown for readability. English examples quote "
      "the Berean Standard Bible (BSB, public domain).")
    w("")
    w("Selection is a seed-42 stratified sample (Hungarian: 3 narrow, 2 broad; "
      "English: 2 narrow, 3 broad).")
    w("")

    summary = []

    for n, qi in enumerate(chosen, 1):
        q = questions[qi]
        slug = HU_SLUG if q["lang"] == "hu" else EN_SLUG
        d = corp[slug]
        exp = set(q["expected_verses"])

        ranked, hr5 = {}, {}
        for lvl in LEVELS:
            sim = q_vecs[qi] @ d["vecs"][lvl].T
            ranked[lvl] = rank_verses(sim, d["chunks"][lvl])
            top5c = [d["chunks"][lvl][c] for c in np.argsort(-sim)[:5]]
            hr5[lvl] = any(set(c["verse_ids"]) & exp for c in top5c)
        fused = rrf([ranked[l] for l in LEVELS])

        shown = {l: flooding_cap(ranked[l], d["v2p"]) for l in LEVELS}
        shown["fused"] = flooding_cap(fused, d["v2p"])

        def first_hit(vids):
            return next((i + 1 for i, v in enumerate(vids) if v in exp), None)

        w(f"## Example {n} — {q['id']}, {q['lang']}, {q['type']}")
        w("")
        w(f"> {q['question']}")
        w("")
        w(f"Corpus: `{slug}` · expected: " + ", ".join(f"`{v}`" for v in q["expected_verses"]))
        w("")
        w("| Variant | Top 5 verse ids | First hit | R@10 | Passage hit@5 |")
        w("|---|---|---|---|---|")
        for lvl in LEVELS + ["fused"]:
            vids = shown[lvl]
            cells = " ".join((f"**`{v}`**⭐" if v in exp else f"`{v}`") for v in vids[:5])
            fh = first_hit(vids)
            r10 = len(set(vids[:10]) & exp) / min(len(exp), 10)
            ph = "—" if lvl == "fused" else ("yes" if hr5[lvl] else "no")
            label = "**all three, RRF**" if lvl == "fused" else LEVEL_LABEL[lvl]
            w(f"| {label} | {cells} | {fh if fh else '—'} | {r10:.2f} | {ph} |")
        w("")

        hits = [v for v in shown["fused"][:10] if v in exp]
        if hits:
            w("What it found:")
            w("")
            for v in hits[:3]:
                if slug == EN_SLUG:
                    w(f"- `{v}` — {d['text'].get(v, '')}")
                else:
                    t = karoli_1908.get(v, "")
                    w(f"- `{v}` — *Károli 1908, for orientation:* {t}")
            w("")

        notes = []
        fv, vv = first_hit(shown["fused"]), first_hit(shown["verse"])
        if fv and vv and fv < vv:
            notes.append(f"fusion moved the first hit from rank {vv} to {fv}")
        elif fv and vv and fv > vv:
            notes.append(f"fusion pushed the first hit from rank {vv} down to {fv}")
        if vv and not first_hit(shown["pericope"]):
            notes.append("pericope-only found nothing in its top 10 while verse-only did")
        if first_hit(shown["pericope"]) and not vv:
            notes.append("only the pericope level found anything")
        r10v = len(set(shown["verse"][:10]) & exp) / min(len(exp), 10)
        r10f = len(set(shown["fused"][:10]) & exp) / min(len(exp), 10)
        if r10f > r10v:
            notes.append(f"fusion raised Recall@10 from {r10v:.2f} to {r10f:.2f}")
        elif r10f < r10v:
            notes.append(f"fusion lowered Recall@10 from {r10v:.2f} to {r10f:.2f}")
        if not any(first_hit(shown[l]) for l in LEVELS + ["fused"]):
            notes.append("no variant found an expected verse in its top 10")
        if notes:
            w("Observed: " + "; ".join(notes) + ".")
            w("")

        summary.append({
            "id": q["id"],
            "lang": q["lang"],
            "tag": q["type"],
            "r10_verse": r10v,
            "r10_fused": r10f,
            "fh_verse": vv,
            "fh_fused": fv,
            "peri": first_hit(shown["pericope"]),
        })

    w("## What the ten examples show")
    w("")
    w("| Question | Lang | Tag | R@10 verse | R@10 fused | First hit verse | First hit fused | First hit pericope |")
    w("|---|---|---|---|---|---|---|---|")
    for s in summary:
        w(f"| `{s['id']}` | {s['lang']} | {s['tag']} | {s['r10_verse']:.2f} | "
          f"{s['r10_fused']:.2f} | {s['fh_verse'] or '—'} | {s['fh_fused'] or '—'} | "
          f"{s['peri'] or '—'} |")
    w("")

    up = sum(1 for s in summary if s["r10_fused"] > s["r10_verse"])
    down = sum(1 for s in summary if s["r10_fused"] < s["r10_verse"])
    same = len(summary) - up - down
    peri_blind = sum(1 for s in summary if s["fh_verse"] and not s["peri"])
    nothing = sum(1 for s in summary if not s["fh_verse"] and not s["fh_fused"] and not s["peri"])
    w(f"On this sample of {len(summary)}, fusion raised Recall@10 on {up}, "
      f"lowered it on {down} and left it unchanged on {same}. Pericope-only "
      f"found nothing in its top 10 on {peri_blind} questions that verse-only "
      f"answered, illustrating the §2 findings. "
      + (f"{nothing} question{'s were' if nothing != 1 else ' was'} missed by every variant." if nothing
         else "Every question was answered by at least one variant."))
    w("")
    w("Reproduce this file with:")
    w("")
    w("```bash")
    w("cd gemini && ./.venv/bin/python src/examples.py")
    w("```")

    doc = "\n".join(L) + "\n"

    # Licence guard: assert no Revised Karoli 2011 verses appear in document
    k2011 = json.load(open(PROC_DIR / "hu_karoli_2011.json", encoding="utf-8"))
    leaked = [
        v for v, t in k2011.items()
        if isinstance(t, str) and t.strip() and ((t[:60] in doc) if len(t) >= 60 else (t in doc))
    ]
    if leaked:
        raise SystemExit(
            f"refusing to write examples.md: it contains Revised Karoli 2011 text ({len(leaked)} verses, e.g. {leaked[:3]}), which is prohibited."
        )
    print(f"licence guard passed: 0 of {len(k2011)} Revised Karoli 2011 verses present")

    OUT_FILE.write_text(doc, encoding="utf-8")
    print(f"wrote {OUT_FILE} ({len(L)} lines)")


if __name__ == "__main__":
    main()
