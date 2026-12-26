#!/usr/bin/env python3
"""Word -> Strong's alignment job, v2 (runs on the UpCloud GPU server, never locally).

For every word of kjv / rk2011 / karoli1908 it produces TWO independent candidates:

  neural       multilingual encoder, word vectors (mean of sub-words), cosine similarity against the
               words of the same BSB verse. BSB words carry their real Strong's tag and original-token
               position, so the best BSB word gives the candidate. Score = sqrt(softmax over BSB words
               * softmax over translation words): high only when the two words pick each other.
               When a word covers several original tokens (szívedből = καρδία + σου) content tokens
               are preferred over articles / pronouns / prepositions.
  statistical  IBM Model 1 with a diagonal prior, both directions, trained over the whole Bible
               directly between word stems and Strong's numbers of the original tokens
               (no English in between, so it also covers what the BSB does not translate).

The job does NOT decide: it writes both candidates per word (candidates_<translation>.json.gz).
`pipeline/v2db/apply_alignments.py` combines them locally (plain arithmetic) - thresholds can be changed
without paying for the GPU again.

The encoder + layer is not assumed: several are tried on a sample and the one that agrees most
with the confident statistical links is used (model_selection.json).

Usage: python align_gpu.py --in-bundle /data/in/input_bundle.json.gz --out-dir /data/out
       python align_gpu.py ... --fake --limit 300     # plumbing test: random vectors, no model
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
import time
import unicodedata
from pathlib import Path

import numpy as np

NT_BOOKS = set("Matt Mark Luke John Acts Rom 1Cor 2Cor Gal Eph Phil Col 1Thess 2Thess 1Tim 2Tim Titus "
               "Phlm Heb Jas 1Pet 2Pet 1John 2John 3John Jude Rev".split())

# statistical model
STEM_LEN = 5          # word type = first 5 letters, accents stripped (measured on BSB: 4-7 are equivalent)
LAMBDA = 4.0          # diagonal prior strength
P_NULL = 0.15
EM_ITERS = 8

# neural model
CANDIDATE_MODELS = [
    ("bert-base-multilingual-cased", [6, 7, 8, 9, 10]),
    ("sentence-transformers/LaBSE", [7, 8, 9, 10, 11, 12]),
    ("xlm-roberta-large", [6, 8, 10, 12, 14, 16, 18]),
]
SAMPLE_VERSES = 2000
TEMPERATURE = 0.05
FUNCTION_PENALTY = 0.7    # selection only: a function token must beat a content token by this margin
MAX_SUBWORDS = 256


def log(msg: str):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def norm_key(word: str) -> str:
    s = "".join(ch for ch in unicodedata.normalize("NFD", word.lower()) if not unicodedata.combining(ch))
    return s.strip("'’-_")


# =============================================================== statistical
def _em(pid, norm_of_pid, seg, prior, null_type, n_norm, iters):
    """One direction of IBM Model 1 over a grid of (generated token, generating token) cells.
    pid: cell -> pair type; norm_of_pid: pair type -> generating type; seg: cell -> generated token;
    null_type: generated token -> its type (one extra NULL cell per generated token).
    Returns the posterior of every grid cell."""
    n_pair, n_tok = norm_of_pid.shape[0], null_type.shape[0]
    prob = np.full(n_pair, 1e-3)
    prob_null = np.full(int(null_type.max()) + 1, 1e-3)
    post = None
    for _ in range(iters + 1):
        p = prob[pid] * prior
        pn = prob_null[null_type] * P_NULL
        den = np.bincount(seg, weights=p, minlength=n_tok) + pn
        den[den == 0] = 1.0
        post = p / den[seg]
        c = np.bincount(pid, weights=post, minlength=n_pair)
        tot = np.bincount(norm_of_pid, weights=c, minlength=n_norm)
        tot[tot == 0] = 1.0
        prob = c / tot[norm_of_pid]
        cn = np.bincount(null_type, weights=pn / den, minlength=prob_null.shape[0])
        prob_null = cn / max(cn.sum(), 1e-12)
    return post


def statistical(verses):
    """verses: [(osis, [word], [[pos, strong, is_content]])] of ONE testament.
    Returns {osis: [(index into the verse's original tokens | -1, score)] per word}."""
    t_ids, s_ids = {}, {}
    gi, gj, gt, gs, gdf, gdr, tt_all, ss_all, meta = [], [], [], [], [], [], [], [], []
    ti = sj = 0
    for osis, words, src in verses:
        m, n = len(words), len(src)
        if not m or not n:
            meta.append((osis, m, 0, ti, sj))
            continue
        meta.append((osis, m, n, ti, sj))
        tt = np.array([t_ids.setdefault(norm_key(w)[:STEM_LEN], len(t_ids)) for w in words], dtype=np.int32)
        ss = np.array([s_ids.setdefault(t[1], len(s_ids)) for t in src], dtype=np.int32)
        d = np.exp(-LAMBDA * np.abs(((np.arange(m) + 0.5) / m)[:, None] - ((np.arange(n) + 0.5) / n)[None, :]))
        gdf.append((d / d.sum(1, keepdims=True) * (1 - P_NULL)).astype(np.float32).ravel())
        gdr.append((d / d.sum(0, keepdims=True) * (1 - P_NULL)).astype(np.float32).ravel())
        gi.append(np.repeat(np.arange(ti, ti + m, dtype=np.int32), n))
        gj.append(np.tile(np.arange(sj, sj + n, dtype=np.int32), m))
        gt.append(np.repeat(tt, n))
        gs.append(np.tile(ss, m))
        tt_all.append(tt)
        ss_all.append(ss)
        ti += m
        sj += n
    if not gi:
        return {osis: [(-1, 0.0)] * m for osis, m, _, _, _ in meta}
    gi, gj, gt, gs = (np.concatenate(x) for x in (gi, gj, gt, gs))
    gdf, gdr = np.concatenate(gdf), np.concatenate(gdr)
    tt_all, ss_all = np.concatenate(tt_all), np.concatenate(ss_all)
    n_t, n_s = len(t_ids), len(s_ids)
    uniq, pid = np.unique(gt.astype(np.int64) * n_s + gs, return_inverse=True)
    pid = pid.astype(np.int32)
    a = _em(pid, (uniq % n_s).astype(np.int32), gi, gdf, tt_all, n_s, EM_ITERS)    # P(word | token)
    b = _em(pid, (uniq // n_s).astype(np.int32), gj, gdr, ss_all, n_t, EM_ITERS)   # P(token | word)
    score = a * b
    best = np.zeros(ti)
    np.maximum.at(best, gi, score)
    hit = np.flatnonzero((score == best[gi]) & (score > 0))
    tok, first = np.unique(gi[hit], return_index=True)
    cell = hit[first]
    chosen = np.full(ti, -1, dtype=np.int64)
    chosen[tok] = gj[cell]
    conf = np.zeros(ti)
    conf[tok] = np.sqrt(score[cell])
    out = {}
    for osis, m, n, t0, s0 in meta:
        if not n:
            out[osis] = [(-1, 0.0)] * m
        else:
            out[osis] = [(int(chosen[t0 + i] - s0) if chosen[t0 + i] >= 0 else -1, float(conf[t0 + i]))
                         for i in range(m)]
    return out


def statistical_all(words_by_verse: dict, orig: dict):
    res = {}
    for part in ("OT", "NT"):
        verses = [(o, w, orig.get(o, [])) for o, w in words_by_verse.items()
                  if (o.split(".")[0] in NT_BOOKS) == (part == "NT")]
        res.update(statistical(verses))
    return res


# ==================================================================== neural
class Encoder:
    """Word vectors (mean of sub-word vectors) from the hidden layers of a multilingual encoder."""

    def __init__(self, name: str, layers: list[int], batch_size: int):
        import torch
        from transformers import AutoModel, AutoTokenizer
        self.torch = torch
        self.layers = layers
        self.batch_size = batch_size
        self.tok = AutoTokenizer.from_pretrained(name)
        self.model = AutoModel.from_pretrained(name, output_hidden_states=True).eval().cuda().half()

    def encode(self, sentences: list[list[str]]):
        """sentences: list of word lists. Returns one entry per sentence: {layer: float16 array [n_words, dim]},
        L2-normalised; words lost to truncation get a zero vector."""
        torch = self.torch
        out = [None] * len(sentences)
        order = sorted(range(len(sentences)), key=lambda i: len(sentences[i]))
        for b0 in range(0, len(order), self.batch_size):
            idx = [i for i in order[b0:b0 + self.batch_size] if sentences[i]]
            if not idx:
                continue
            enc = self.tok([sentences[i] for i in idx], is_split_into_words=True, padding=True,
                           truncation=True, max_length=MAX_SUBWORDS, return_tensors="pt")
            with torch.inference_mode():
                hidden = self.model(**{k: v.cuda() for k, v in enc.items()}).hidden_states
            for row, i in enumerate(idx):
                wid = enc.word_ids(row)
                pos = torch.tensor([p for p, w in enumerate(wid) if w is not None], device="cuda")
                wix = torch.tensor([w for w in wid if w is not None], device="cuda")
                n = len(sentences[i])
                vecs = {}
                for layer in self.layers:
                    h = hidden[layer][row].float()
                    v = torch.zeros(n, h.shape[-1], device="cuda").index_add_(0, wix, h[pos])
                    v = v / v.norm(dim=-1, keepdim=True).clamp_min(1e-6)
                    vecs[layer] = v.half().cpu().numpy()
                out[i] = vecs
        return out


class FakeEncoder:
    """Plumbing test only: deterministic random vectors per word string."""

    def __init__(self, name, layers, batch_size):
        self.layers = layers

    def encode(self, sentences):
        out = []
        for s in sentences:
            v = np.stack([np.random.default_rng(abs(hash(norm_key(w))) % 2**32).standard_normal(16) for w in s]) \
                if s else np.zeros((0, 16))
            v = v / np.linalg.norm(v, axis=-1, keepdims=True).clip(1e-6)
            out.append({layer: v.astype(np.float16) for layer in self.layers} if s else None)
        return out


def neural_candidates(tv, bv, bsb_rows, src):
    """tv: [m, d] translation word vectors; bv: [e, d] BSB word vectors;
    bsb_rows: [[surface, word, strong, token_pos]]; src: [[pos, strong, is_content]].
    Returns per translation word: (strong | None, token_pos | None, score, mutual, cosine)."""
    m = tv.shape[0]
    none = [(None, None, 0.0, 0, 0.0)] * m
    tagged = [e for e, r in enumerate(bsb_rows) if r[2]]
    if not m or not tagged:
        return none
    sim = tv.astype(np.float32) @ bv.astype(np.float32).T                      # [m, e]
    z = sim / TEMPERATURE
    pf = np.exp(z - z.max(1, keepdims=True))
    pf /= pf.sum(1, keepdims=True)                                             # over BSB words
    pr = np.exp(z - z.max(0, keepdims=True))
    pr /= pr.sum(0, keepdims=True)                                             # over translation words
    score = np.sqrt(pf * pr)
    content = {t[0]: t[2] for t in src}
    weight = np.array([1.0 if (r[3] is None or content.get(r[3], 1)) else FUNCTION_PENALTY for r in bsb_rows])
    untagged = np.array([0.0 if r[2] else 1.0 for r in bsb_rows])
    sel = score * weight - untagged                                            # never pick an untagged BSB word
    best_e = sel.argmax(1)
    row_of_col = score.argmax(0)                                               # each BSB word's favourite translation word
    out = []
    for i in range(m):
        e = int(best_e[i])
        r = bsb_rows[e]
        out.append((r[2], r[3], float(score[i, e]), int(row_of_col[e] == i), float(sim[i, e])))
    return out


def agreement(neu, stat, src):
    """Share of confidently statistically-linked content words where the neural candidate has the same Strong's."""
    ok = n = 0
    for (strong, _, _, _, _), (j, s) in zip(neu, stat):
        if j >= 0 and s >= 0.8 and src[j][2]:
            n += 1
            ok += strong == src[j][1]
    return ok, n


# ====================================================================== main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in-bundle", default="/data/in/input_bundle.json.gz")
    ap.add_argument("--out-dir", default="/data/out")
    ap.add_argument("--batch-size", type=int, default=64)
    ap.add_argument("--num-workers", type=int, default=8)       # accepted for cloud-init compatibility, unused
    ap.add_argument("--fake", action="store_true", help="plumbing test with random vectors (no model)")
    ap.add_argument("--limit", type=int, default=0, help="only the first N verses of each testament")
    args = ap.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    t_start = time.time()

    log(f"loading {args.in_bundle}")
    with gzip.open(args.in_bundle, "rt", encoding="utf-8") as f:
        bundle = json.load(f)
    orig, bsb, targets = bundle["orig"], bundle["bsb"], bundle["targets"]
    if args.limit:
        keep = set(list(bsb)[:args.limit]) | set([o for o in bsb if o.split(".")[0] in NT_BOOKS][:args.limit])
        bsb = {o: v for o, v in bsb.items() if o in keep}
        targets = {t: {o: v for o, v in vs.items() if o in keep} for t, vs in targets.items()}
    stats = {"translations": {}}

    # ---- statistical candidates (CPU, about a minute)
    stat = {}
    for tid, verses in targets.items():
        log(f"statistical alignment: {tid}")
        stat[tid] = statistical_all({o: [w for _, w in rows] for o, rows in verses.items()}, orig)

    # how good is the statistical model? run it on the BSB text and compare with the BSB's real tags
    log("statistical alignment: bsb (accuracy check against its real tags)")
    chk = statistical_all({o: [r[1] for r in rows] for o, rows in bsb.items()}, orig)
    acc = {}
    for th in (0.3, 0.5, 0.8):
        tp = fp = n = 0
        for o, rows in bsb.items():
            src = orig.get(o, [])
            for r, (j, s) in zip(rows, chk[o]):
                if not r[2] or r[3] is None or not {t[0]: t[2] for t in src}.get(r[3]):
                    continue                                   # content words with a real tag only
                n += 1
                if j >= 0 and s >= th:
                    tp += src[j][1] == r[2]
                    fp += src[j][1] != r[2]

        acc[str(th)] = {"precision": round(tp / max(1, tp + fp), 4), "recall": round(tp / max(1, n), 4)}
    stats["statistical_vs_bsb_gold_content_words"] = acc
    log(f"  {acc}")

    # ---- choose encoder + layer on a sample of rk2011
    Enc = FakeEncoder if args.fake else Encoder
    main_tid = "rk2011" if "rk2011" in targets else next(iter(targets))
    common = [o for o in targets[main_tid] if o in bsb and orig.get(o)]
    sample = common[::max(1, len(common) // SAMPLE_VERSES)]
    selection = []
    for name, layers in CANDIDATE_MODELS:
        log(f"model selection: {name} layers {layers} on {len(sample):,} verses")
        try:
            enc = Enc(name, layers, args.batch_size)
            tvs = enc.encode([[w for _, w in targets[main_tid][o]] for o in sample])
            bvs = enc.encode([[r[1] for r in bsb[o]] for o in sample])
        except Exception as e:                                  # one model failing must not kill the job
            log(f"  FAILED: {e!r}")
            continue
        for layer in layers:
            ok = n = 0
            for o, tv, bv in zip(sample, tvs, bvs):
                if tv is None or bv is None:
                    continue
                a, b = agreement(neural_candidates(tv[layer], bv[layer], bsb[o], orig[o]), stat[main_tid][o], orig[o])
                ok, n = ok + a, n + b
            selection.append({"model": name, "layer": layer, "agreement": round(ok / max(1, n), 4), "words": n})
            log(f"  layer {layer}: agreement {ok / max(1, n):.4f} ({n:,} words)")
        del enc
        if not args.fake:
            import torch
            torch.cuda.empty_cache()
    if not selection:
        raise SystemExit("no encoder could be loaded")
    best = max(selection, key=lambda r: r["agreement"])
    log(f"selected {best}")
    (out_dir / "model_selection.json").write_text(json.dumps({"selected": best, "all": selection}, indent=2))
    stats["encoder"] = best

    # ---- full run with the selected encoder
    enc = Enc(best["model"], [best["layer"]], args.batch_size)
    layer = best["layer"]
    bsb_keys = list(bsb)
    log(f"encoding BSB ({len(bsb_keys):,} verses)")
    bvecs = dict(zip(bsb_keys, enc.encode([[r[1] for r in bsb[o]] for o in bsb_keys])))
    for tid, verses in targets.items():
        log(f"encoding + aligning {tid} ({len(verses):,} verses)")
        keys = list(verses)
        tvecs = enc.encode([[w for _, w in verses[o]] for o in keys])
        cands, counts = {}, {"words": 0, "neural": 0, "statistical": 0, "same_strong": 0}
        for o, tv in zip(keys, tvecs):
            rows, src = verses[o], orig.get(o, [])
            bv = bvecs.get(o)
            if tv is not None and bv is not None:
                neu = neural_candidates(tv[layer], bv[layer], bsb[o], src)
            else:
                neu = [(None, None, 0.0, 0, 0.0)] * len(rows)
            rec = []
            for (ns, npos, nscore, mutual, cos), (j, s) in zip(neu, stat[tid][o]):
                ss, spos = (src[j][1], src[j][0]) if j >= 0 else (None, None)
                rec.append([ns, npos, round(nscore, 3), mutual, round(cos, 3), ss, spos, round(s, 3)])
                counts["words"] += 1
                counts["neural"] += ns is not None and nscore >= 0.3
                counts["statistical"] += ss is not None and s >= 0.3
                counts["same_strong"] += ns is not None and ns == ss
            cands[o] = rec
        with gzip.open(out_dir / f"candidates_{tid}.json.gz", "wt", encoding="utf-8") as f:
            json.dump(cands, f, separators=(",", ":"))
        stats["translations"][tid] = counts
        log(f"  {counts}")

    stats["elapsed_seconds"] = round(time.time() - t_start, 1)
    (out_dir / "alignment_stats_v2.json").write_text(json.dumps(stats, indent=2))
    (out_dir / "DONE").write_text(f"DONE v2 at {time.strftime('%Y-%m-%dT%H:%M:%SZ')}\n")
    log(f"finished in {stats['elapsed_seconds']}s")


if __name__ == "__main__":
    sys.exit(main())
