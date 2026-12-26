"""Measure BEREL tokenizer fragmentation per language -> results/e4_tokens.csv.

This is the cleanest statement of the vocabulary problem: it is a property of the
tokenizer and the text, independent of GPU load or batch size (unlike a
wall-clock encode ratio, which is confounded by both).
"""
import csv, json
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
BEREL = "dicta-il/BEREL_3.0"


def main():
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(BEREL)
    pairs = json.load(open(ROOT / "data" / "e4_pairs.json", encoding="utf-8"))
    rows_in = pairs["train"] + pairs["test"]

    vocab = tok.get_vocab()
    latin = sum(1 for t in vocab if any("a" <= c.lower() <= "z" for c in t))

    out = []
    for side, label in (("hbo", "Biblical Hebrew (WLC)"), ("en", "English (BSB)")):
        lens = np.array([len(tok(r[side])["input_ids"]) for r in rows_in])
        out.append({
            "language": label, "field": side, "n_verses": len(lens),
            "mean_tokens": round(float(lens.mean()), 2),
            "p50": int(np.percentile(lens, 50)), "p90": int(np.percentile(lens, 90)),
            "p95": int(np.percentile(lens, 95)), "p99": int(np.percentile(lens, 99)),
            "max": int(lens.max()),
            "pct_fit_64": round(100 * float((lens <= 64).mean()), 1),
            "pct_fit_128": round(100 * float((lens <= 128).mean()), 1),
        })
        print(out[-1])

    p = ROOT / "results" / "e4_tokens.csv"
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    meta = {"vocab_size": len(vocab), "vocab_entries_with_latin": latin,
            "fragmentation_ratio_en_over_hbo": round(out[1]["mean_tokens"] / out[0]["mean_tokens"], 2)}
    json.dump(meta, open(ROOT / "results" / "e4_tokens_meta.json", "w"), indent=2)
    print(meta)
    print("wrote", p)


if __name__ == "__main__":
    main()
