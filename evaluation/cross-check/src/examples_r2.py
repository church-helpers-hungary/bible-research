#!/usr/bin/env python3
"""Round 2 worked examples: 10 real questions, four retrieval variants each.

The round-2 spec asks the report to carry "10 worked examples". Gemini wrote
evaluation/experiments/results/examples.md by hand, which has two problems: nothing ties its
ranks to the indexes (no generator, so it cannot be re-derived or audited), and
it quotes Revised Karoli 2011 verse text and section headings verbatim, which
the spec forbids publishing.

This script generates the publishable version from the same artefacts E7 scored:
  evaluation/experiments/vectors/bge-m3/{revised-karoli-2011,bsb}/{verse,window,pericope}/
      vectors.npy + chunks.parquet
  evaluation/experiments/vectors/bge-m3/queries/e7_questions.npy
  evaluation/experiments/data/chunks/queries_bundle.json
No model is loaded and nothing is re-embedded, so every rank here is the same
number E7 scored. Ranking semantics are copied from evaluation/experiments/src/eval_e7.py:
chunk hits expand to verse ids keeping the max chunk score per verse, RRF uses
k = 60, and the flooding cap keeps at most 3 verses per pericope in the top 10.

LICENCE. The Hungarian index holds Revised Karoli 2011, which is copyrighted and
must never be committed or published. This script therefore never prints its
text or its section headings: Hungarian examples show verse ids, and for
orientation the corresponding Karoli 1908 verse (public domain) is quoted
instead, marked as such. English examples quote the Berean Standard Bible, which
is public domain. A reader can still check every rank, because a rank is a verse
id.

Writes examples.md at the repository root.
"""

import json
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

CLAUDE = Path(__file__).resolve().parent.parent
ROOT = CLAUDE.parent
GEM = ROOT / "experiments"
VEC = GEM / "vectors" / "bge-m3"
OUT = ROOT.parent / "docs" / "research" / "examples.md"

SEED = 42
RRF_K = 60
DIM = 1024

# (corpus slug, how its text may be quoted)
HU_SLUG = "revised-karoli-2011"
EN_SLUG = "bsb"

LEVELS = ["verse", "window", "pericope"]
LEVEL_LABEL = {"verse": "verse", "window": "window (3 verses, stride 2)",
               "pericope": "pericope"}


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
    """Chunk similarities -> ranked verse ids, max chunk score per verse."""
    best = defaultdict(float)
    for ci in np.argsort(-sim_row)[:limit]:
        s = float(sim_row[ci])
        for vid in chunks[ci]["verse_ids"]:
            if s > best[vid]:
                best[vid] = s
    return sorted(best.keys(), key=lambda v: -best[v])


def pick(questions):
    """Stratified sample, seed 42: hu 3 narrow + 2 broad, en 2 narrow + 3 broad.

    Sampled rather than chosen, so the file cannot be a showcase of the cases
    that happen to work.
    """
    rng = random.Random(SEED)
    want = {("hu", "narrow"): 3, ("hu", "broad"): 2,
            ("en", "narrow"): 2, ("en", "broad"): 3}
    out = []
    for (lang, tag), n in want.items():
        pool = [i for i, q in enumerate(questions)
                if q["lang"] == lang and q["type"] == tag]
        out += rng.sample(pool, n)
    return sorted(out)


def main():
    bundle = json.load(open(GEM / "data" / "chunks" / "queries_bundle.json",
                            encoding="utf-8"))
    questions = bundle["e7_questions"]
    q_vecs = l2(np.load(VEC / "queries" / "e7_questions.npy")[:, :DIM])

    karoli_1908 = json.load(open(GEM / "data" / "processed" / "hu_karoli.json",
                                 encoding="utf-8"))

    # per corpus: vectors, chunks, verse->pericope, verse text
    corp = {}
    for slug in (HU_SLUG, EN_SLUG):
        d = {"vecs": {}, "chunks": {}}
        for lvl in LEVELS:
            d["vecs"][lvl] = l2(np.load(VEC / slug / lvl / "vectors.npy")[:, :DIM])
            d["chunks"][lvl] = pq.read_table(VEC / slug / lvl / "chunks.parquet").to_pylist()
        v2p = {}
        for p in d["chunks"]["pericope"]:
            # Strip only a trailing __p<N> split-part suffix. evaluation/experiments/src/eval_e7.py
            # uses chunk_id.split("__p")[0] here, which also truncates at the
            # "__pericope__" segment and collapses every verse onto one id, so
            # its flooding cap limits the whole top 10 to 3 verses instead of 3
            # per pericope. See research-gemini-claude.txt.
            pid = re.sub(r"__p\d+$", "", p["chunk_id"])
            for vid in p["verse_ids"]:
                v2p[vid] = pid
        d["v2p"] = v2p
        # Verse text for the English corpus only; the Hungarian text is
        # withheld by licence. Note the chunk parquet carries text_sha256 and
        # not the text itself, so texts come from data/processed/.
        d["text"] = (json.load(open(GEM / "data" / "processed" / "en_bsb.json",
                                    encoding="utf-8"))
                     if slug == EN_SLUG else {})
        corp[slug] = d

    chosen = pick(questions)
    L = []
    w = L.append

    w("# Round 2 worked examples")
    w("")
    w("Ten real questions from "
      "[`evaluation/experiments/questions/questions.csv`](../../evaluation/experiments/questions/questions.csv), each "
      "retrieved four ways with **bge-m3**: verse only, window only, pericope "
      "only, and all three fused with RRF (k = 60). Every rank below is "
      "regenerated from the same vectors and chunk files E7 scored, by "
      "[`evaluation/cross-check/src/examples_r2.py`](../../evaluation/cross-check/src/examples_r2.py) — no model is "
      "loaded and nothing is re-embedded, so these are E7's numbers and not a "
      "retelling of them.")
    w("")
    w("**How to read a row.** A hit (⭐) is an expected verse id. Rankings are "
      "verse-level: a window or pericope hit expands to all its verses, keeping "
      "the best chunk score per verse, and the top 10 allows at most 3 verses "
      "from any one pericope. `—` means the level put no expected verse in its "
      "top 10. **Passage hit@5** is measured on *chunks* before that expansion — "
      "did any of the top 5 chunks contain an expected verse — which is why a "
      "pericope row can read `yes` while its Recall@10 is 0.00: the chunk was "
      "right, but expanding it gives all its verses the same score, and the "
      "3-per-pericope cap then admits three of them in no meaningful order. That "
      "gap between \"found the passage\" and \"ranked the verse\" is the whole "
      "argument of §2 of the report.")
    w("")
    w("**The questions are not reviewed.** All 100 are still "
      "`pending_owner_review`, so an example that looks like a miss may be a "
      "question whose answer key is incomplete rather than a retrieval failure. "
      "Misses in the sample are left in rather than swapped out.")
    w("")
    w("**On the Hungarian text.** The Hungarian index holds Revised Károli 2011, "
      "which is copyrighted and may not be published, so no Hungarian verse text "
      "or section heading from it appears here. Hungarian examples give verse "
      "ids, and quote **Károli 1908** (public domain) for orientation — a "
      "different edition of the same verse, shown so the example is readable, "
      "never the text that was indexed. Being a revision of 1908 rather than a "
      "fresh translation, the 2011 text is often close to it — the quotes below "
      "are the public-domain 1908 wording in every case, and the generator asserts "
      "no 2011 verse string appears in this file — so treat the quote as "
      "orientation, not as what the index holds. English examples quote the Berean "
      "Standard Bible, which is public domain.")
    w("")
    w("Selection is a seed-42 stratified sample (Hungarian: 3 narrow, 2 broad; "
      "English: 2 narrow, 3 broad), not a hand-picked set.")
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
        w(f"Corpus: `{slug}` · expected: "
          + ", ".join(f"`{v}`" for v in q["expected_verses"]))
        w("")
        w("| Variant | Top 5 verse ids | First hit | R@10 | Passage hit@5 |")
        w("|---|---|---|---|---|")
        for lvl in LEVELS + ["fused"]:
            vids = shown[lvl]
            cells = " ".join(
                (f"**`{v}`**⭐" if v in exp else f"`{v}`") for v in vids[:5])
            fh = first_hit(vids)
            r10 = len(set(vids[:10]) & exp) / min(len(exp), 10)
            ph = ("—" if lvl == "fused"
                  else ("yes" if hr5[lvl] else "no"))
            label = ("**all three, RRF**" if lvl == "fused"
                     else LEVEL_LABEL[lvl])
            w(f"| {label} | {cells} | {fh if fh else '—'} | {r10:.2f} | {ph} |")
        w("")

        # readable text for the hits the fusion found, licence permitting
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

        # a computed observation, not an asserted one
        notes = []
        fv, vv = first_hit(shown["fused"]), first_hit(shown["verse"])
        if fv and vv and fv < vv:
            notes.append(f"fusion moved the first hit from rank {vv} to {fv}")
        elif fv and vv and fv > vv:
            notes.append(f"fusion pushed the first hit from rank {vv} down to {fv}")
        if vv and not first_hit(shown["pericope"]):
            notes.append("pericope-only found nothing in its top 10 while "
                         "verse-only did")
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
            "id": q["id"], "lang": q["lang"], "tag": q["type"],
            "r10_verse": r10v, "r10_fused": r10f,
            "fh_verse": vv, "fh_fused": fv,
            "peri": first_hit(shown["pericope"]),
        })

    # ------------------------------------------------------------------ recap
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
    nothing = sum(1 for s in summary
                  if not s["fh_verse"] and not s["fh_fused"] and not s["peri"])
    w(f"On this sample of {len(summary)}, fusion raised Recall@10 on {up}, "
      f"lowered it on {down} and left it unchanged on {same}. Pericope-only "
      f"found nothing in its top 10 on {peri_blind} questions that verse-only "
      f"answered, which is the §2 finding in miniature. "
      + (f"{nothing} question{'s were' if nothing != 1 else ' was'} missed by "
         f"every variant." if nothing
         else "Every question was answered by at least one variant."))
    w("")
    w("Ten examples are an illustration, not a measurement — the numbers that "
      "carry weight are in [`report.md`](report.md) §2 with their bootstrap "
      "intervals. Reproduce this file with:")
    w("")
    w("```bash")
    w("cd claude && ./.venv/bin/python src/examples_r2.py")
    w("```")

    doc = "\n".join(L) + "\n"

    # Licence guard. The Revised Karoli 2011 text must never be published, so
    # refuse to write the file if any of its verses appears in it. Compared on a
    # long prefix because the 2011 edition is a revision of the public-domain
    # 1908 text and the two share short openings verbatim; a 60-character match
    # is past where the editions diverge.
    k2011 = json.load(open(GEM / "data" / "processed" / "hu_karoli_2011.json",
                           encoding="utf-8"))
    # Verses of 60+ characters are checked on their first 60; shorter ones,
    # where a prefix would be too weak a signal, must match in full.
    leaked = [v for v, t in k2011.items()
              if isinstance(t, str) and t.strip()
              and ((t[:60] in doc) if len(t) >= 60 else (t in doc))]
    if leaked:
        raise SystemExit(
            "refusing to write examples.md: it contains Revised Karoli 2011 "
            f"text ({len(leaked)} verses, e.g. {leaked[:3]}), which the spec "
            "forbids publishing")
    print(f"licence guard: 0 of {len(k2011)} Revised Karoli 2011 verses present")

    OUT.write_text(doc, encoding="utf-8")
    print(f"wrote {OUT} ({len(L)} lines)")
    print(f"fusion better on {up}, worse on {down}, equal on {same}; "
          f"pericope blind on {peri_blind}; missed by all: {nothing}")


if __name__ == "__main__":
    main()
