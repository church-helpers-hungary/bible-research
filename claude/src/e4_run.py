"""E4: frozen vs contrastively fine-tuned BEREL on hbo<->en retrieval.

Stage 1  measure frozen BEREL_3.0 (mean-pooled) as the baseline.
Stage 2  contrastive fine-tune (MultipleNegativesRankingLoss) on train books.
Stage 3  re-measure on the same held-out queries and report the delta.

Train/test are split BY BOOK, so no verse from a test book is ever seen.
"""
import argparse, json, os, time, csv
from pathlib import Path
import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
MODELS_DIR = ROOT / "data" / "models"
EMB_DIR = ROOT / "data" / "embeddings"
BEREL = "dicta-il/BEREL_3.0"
SEED = 42

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from e4_eval import load_pairs, sample_queries, retrieval_metrics, l2  # noqa: E402


def device():
    if torch.backends.mps.is_available():
        return "mps"
    return "cuda" if torch.cuda.is_available() else "cpu"


def build_st_model(path=BEREL, max_seq_length=128, freeze_embeddings=False):
    """BEREL is an MLM, not a sentence model: Transformer + explicit MEAN pooling."""
    from sentence_transformers import SentenceTransformer, models
    # eager attention: torch's MPS backend has no scaled_dot_product_attention
    # kernel that supports dropout, which GradCache's recomputation pass triggers.
    word = models.Transformer(path, max_seq_length=max_seq_length,
                              model_args={"attn_implementation": "eager"})
    pool = models.Pooling(word.get_word_embedding_dimension(), pooling_mode="mean")
    if freeze_embeddings:
        # BEREL's 128k-vocab word-embedding table is 98.3M of its 184.3M params (53%).
        # Freezing it removes ~1.6 GB of AdamW state + gradients, which is what makes
        # this trainable at all inside 8 GB of unified memory.
        emb = word.auto_model.embeddings.word_embeddings
        emb.weight.requires_grad = False
    return SentenceTransformer(modules=[word, pool], device=device())


def encode(model, texts, batch_size=128, cache=None):
    """Encode, L2-normalize, and cache to data/embeddings/<cache>.npy per the spec."""
    if cache:
        EMB_DIR.mkdir(parents=True, exist_ok=True)
        f = EMB_DIR / f"{cache}.npy"
        if f.exists():
            v = np.load(f)
            if len(v) == len(texts):
                print(f"    [cache hit] {f.name}")
                return v, 0.0
    t0 = time.perf_counter()
    v = model.encode(texts, batch_size=batch_size, convert_to_numpy=True,
                     normalize_embeddings=True, show_progress_bar=False)
    v = l2(v)
    dt = time.perf_counter() - t0
    if cache:
        np.save(EMB_DIR / f"{cache}.npy", v)
    return v, dt


def evaluate(model, pairs, tag, rows):
    """hbo->en and en->hbo with queries from held-out books, corpus = all pairs."""
    all_rows = pairs["train"] + pairs["test"]
    corpus_keys = [r["osis"] for r in all_rows]
    queries = sample_queries(pairs["test"])
    q_keys = [r["osis"] for r in queries]

    slug = tag.replace("/", "_")
    hbo_corpus, t_h = encode(model, [r["hbo"] for r in all_rows], cache=f"{slug}_hbo_corpus")
    en_corpus, t_e = encode(model, [r["en"] for r in all_rows], cache=f"{slug}_en_corpus")
    q_hbo, _ = encode(model, [r["hbo"] for r in queries], cache=f"{slug}_hbo_q")
    q_en, _ = encode(model, [r["en"] for r in queries], cache=f"{slug}_en_q")

    for direction, qv, cv in (("hbo->en", q_hbo, en_corpus), ("en->hbo", q_en, hbo_corpus)):
        m = retrieval_metrics(qv, q_keys, cv, corpus_keys)
        m.update(model=tag, direction=direction)
        m["encode_seconds_hbo_corpus"] = round(t_h, 1)
        m["encode_seconds_en_corpus"] = round(t_e, 1)
        rows.append(m)
        with open(RESULTS / "e4_rows.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(m) + "\n")
        print(f"  {tag:18} {direction:9} R@1={m['recall@1']:.4f} R@5={m['recall@5']:.4f} "
              f"R@10={m['recall@10']:.4f} MRR={m['mrr']:.4f}")
    print(f"  (encode: hbo corpus {t_h:.1f}s, en corpus {t_e:.1f}s, {len(all_rows)} verses each)")
    return rows


def finetune(pairs, epochs, batch_size, lr, out_dir, mini_batch_size=4,
             freeze_embeddings=True, max_seq_length=128):
    from sentence_transformers import InputExample, losses
    from torch.utils.data import DataLoader

    model = build_st_model(max_seq_length=max_seq_length,
                           freeze_embeddings=freeze_embeddings)
    tr = sum(p.numel() for p in model.parameters() if p.requires_grad)
    tot = sum(p.numel() for p in model.parameters())
    print(f"  trainable {tr/1e6:.1f}M of {tot/1e6:.1f}M params "
          f"(embeddings {'FROZEN' if freeze_embeddings else 'trainable'})")
    examples = [InputExample(texts=[r["hbo"], r["en"]]) for r in pairs["train"]]
    torch.manual_seed(SEED)
    loader = DataLoader(examples, shuffle=True, batch_size=batch_size, drop_last=True,
                        generator=torch.Generator().manual_seed(SEED))
    # GradCache: keeps `batch_size` in-batch negatives (which is what MNRL's signal
    # depends on) while only ever holding `mini_batch_size` sequences of activations.
    loss = losses.CachedMultipleNegativesRankingLoss(model, mini_batch_size=mini_batch_size)
    steps = len(loader) * epochs
    print(f"  training: {len(examples)} pairs, {len(loader)} steps/epoch x {epochs} = {steps} steps")
    t0 = time.perf_counter()
    model.fit(train_objectives=[(loader, loss)], epochs=epochs,
              warmup_steps=int(0.1 * steps), optimizer_params={"lr": lr},
              show_progress_bar=True, use_amp=False)
    dt = time.perf_counter() - t0
    out_dir.mkdir(parents=True, exist_ok=True)
    model.save(str(out_dir))
    print(f"  trained in {dt/60:.1f} min -> {out_dir}")
    return model, dt


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--epochs", type=int, default=1)
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--lr", type=float, default=2e-5)
    ap.add_argument("--skip-baseline", action="store_true")
    ap.add_argument("--mini-batch-size", type=int, default=4,
                    help="GradCache chunk; bounds activation memory")
    ap.add_argument("--max-seq", type=int, default=128,
                    help="128 keeps 99.6%% of English verses untruncated")
    ap.add_argument("--no-freeze-embeddings", action="store_true")
    args = ap.parse_args()

    RESULTS.mkdir(parents=True, exist_ok=True)
    pairs = load_pairs()
    print(f"device={device()}  train={pairs['n_train']} test={pairs['n_test']} "
          f"test_books={len(pairs['test_books'])}")

    rows, meta = [], {"device": device(), **{k: pairs[k] for k in
                      ("n_paired", "n_train", "n_test", "train_books", "test_books")},
                      "epochs": args.epochs, "batch_size": args.batch_size, "lr": args.lr,
                      "mini_batch_size": args.mini_batch_size, "max_seq": args.max_seq,
                      "embeddings_frozen": not args.no_freeze_embeddings,
                      "loss": "CachedMultipleNegativesRankingLoss"}

    if not args.skip_baseline:
        print("\n=== Stage 1: frozen BEREL_3.0 (mean-pooled) ===")
        frozen = build_st_model()
        evaluate(frozen, pairs, "BEREL-frozen", rows)
        del frozen

    print("\n=== Stage 2: contrastive fine-tune ===")
    tuned_dir = MODELS_DIR / "berel-e4-finetuned"
    tuned, train_secs = finetune(pairs, args.epochs, args.batch_size, args.lr, tuned_dir,
                                 mini_batch_size=args.mini_batch_size,
                                 freeze_embeddings=not args.no_freeze_embeddings,
                                 max_seq_length=args.max_seq)
    meta["train_seconds"] = round(train_secs, 1)

    print("\n=== Stage 3: fine-tuned BEREL ===")
    evaluate(tuned, pairs, "BEREL-finetuned", rows)

    jl = RESULTS / "e4_rows.jsonl"
    seen, durable = set(), []
    if jl.exists():
        for line in open(jl, encoding="utf-8"):
            r = json.loads(line)
            k = (r["model"], r["direction"])
            if k not in seen:
                seen.add(k)
                durable.append(r)
    fields = ["model", "direction", "recall@1", "recall@5", "recall@10", "mrr",
              "n_queries", "n_corpus", "encode_seconds_hbo_corpus", "encode_seconds_en_corpus"]
    with open(RESULTS / "e4.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in durable:
            w.writerow(r)
    json.dump(meta, open(RESULTS / "e4_meta.json", "w"), indent=2)
    print(f"\nwrote {RESULTS/'e4.csv'}")


if __name__ == "__main__":
    main()
