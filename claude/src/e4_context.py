"""E4 context: M1 (bge-m3) on the SAME held-out queries and corpus as E4.

Without this, "fine-tuning helped BEREL" is unanchored -- the decision the
report has to make is whether a tuned Hebrew-only encoder is worth having at
all when an off-the-shelf multilingual model is available.
"""
import csv, json, sys, time
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from e4_eval import load_pairs, sample_queries, retrieval_metrics, l2  # noqa: E402
from e4_run import device  # noqa: E402

MODELS = {"M1-bge-m3": "BAAI/bge-m3"}


def main():
    from sentence_transformers import SentenceTransformer
    pairs = load_pairs()
    all_rows = pairs["train"] + pairs["test"]
    corpus_keys = [r["osis"] for r in all_rows]
    queries = sample_queries(pairs["test"])
    q_keys = [r["osis"] for r in queries]
    print(f"device={device()} corpus={len(all_rows)} queries={len(q_keys)}")

    out = []
    for tag, hf in MODELS.items():
        m = SentenceTransformer(hf, device=device())
        def enc(texts, bs=32):
            return l2(m.encode(texts, batch_size=bs, convert_to_numpy=True,
                               normalize_embeddings=True, show_progress_bar=True))
        t0 = time.perf_counter()
        hbo_c = enc([r["hbo"] for r in all_rows])
        en_c = enc([r["en"] for r in all_rows])
        q_h = enc([r["hbo"] for r in queries])
        q_e = enc([r["en"] for r in queries])
        secs = time.perf_counter() - t0
        for direction, qv, cv in (("hbo->en", q_h, en_c), ("en->hbo", q_e, hbo_c)):
            mm = retrieval_metrics(qv, q_keys, cv, corpus_keys)
            mm.update(model=tag, direction=direction)
            out.append(mm)
            print(f"  {tag:12} {direction:9} R@1={mm['recall@1']:.4f} R@5={mm['recall@5']:.4f} "
                  f"R@10={mm['recall@10']:.4f} MRR={mm['mrr']:.4f}")
        print(f"  encode total {secs/60:.1f} min for {2*len(all_rows)+2*len(q_keys)} texts")
        del m

    p = ROOT / "results" / "e4_context.csv"
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["model", "direction", "recall@1", "recall@5",
                                          "recall@10", "mrr", "n_queries", "n_corpus"])
        w.writeheader()
        for r in out:
            w.writerow(r)
    print("wrote", p)


if __name__ == "__main__":
    main()
