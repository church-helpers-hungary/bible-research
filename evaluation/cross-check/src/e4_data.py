"""E4: build Hebrew-English verse pairs with a leakage-free by-book split.

Reuses Gemini's preprocessed corpora (../experiments/data/processed/) so that E4 is
measured on exactly the same text as E1-E3.
"""
import json, random, argparse
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]
GEM = ROOT.parent / "experiments" / "data" / "processed"
OUT = ROOT / "data"
SEED = 42
TEST_FRACTION = 0.20


def book_of(osis: str) -> str:
    return osis.rsplit(".", 2)[0]


def build():
    hbo = json.load(open(GEM / "hbo_wlc.json", encoding="utf-8"))
    en = json.load(open(GEM / "en_bsb.json", encoding="utf-8"))

    # Pair only on exact OSIS key match, per the spec.
    keys = sorted(set(hbo) & set(en), key=lambda k: (k.split(".")[0], int(k.split(".")[1]), int(k.split(".")[2])))
    dropped_hbo = sorted(set(hbo) - set(en))
    dropped_en_ot = sorted(k for k in set(en) - set(hbo) if book_of(k) in {book_of(x) for x in hbo})

    by_book = {}
    for k in keys:
        by_book.setdefault(book_of(k), []).append(k)

    # Hold out whole books (seed 42) until ~20% of paired verses are in test.
    books = sorted(by_book)
    rng = random.Random(SEED)
    shuffled = books[:]
    rng.shuffle(shuffled)
    target = int(len(keys) * TEST_FRACTION)
    test_books, n = [], 0
    for b in shuffled:
        if n >= target:
            break
        test_books.append(b)
        n += len(by_book[b])
    test_books = sorted(test_books)
    train_books = [b for b in books if b not in set(test_books)]

    train_keys = [k for b in train_books for k in by_book[b]]
    test_keys = [k for b in test_books for k in by_book[b]]
    assert not (set(train_books) & set(test_books))
    assert not (set(train_keys) & set(test_keys))

    payload = {
        "seed": SEED,
        "test_fraction_target": TEST_FRACTION,
        "n_paired": len(keys),
        "n_train": len(train_keys),
        "n_test": len(test_keys),
        "test_fraction_actual": round(len(test_keys) / len(keys), 4),
        "train_books": train_books,
        "test_books": test_books,
        "dropped": {
            "hbo_without_en_match": len(dropped_hbo),
            "en_ot_without_hbo_match": len(dropped_en_ot),
            "hbo_dropped_by_book": dict(Counter(book_of(k) for k in dropped_hbo).most_common()),
        },
        "train": [{"osis": k, "hbo": hbo[k], "en": en[k]} for k in train_keys],
        "test": [{"osis": k, "hbo": hbo[k], "en": en[k]} for k in test_keys],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "e4_pairs.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)

    print(f"paired verses      : {len(keys)}")
    print(f"  dropped (hbo->en): {len(dropped_hbo)}")
    print(f"  dropped (en->hbo): {len(dropped_en_ot)}")
    print(f"train: {len(train_keys)} verses / {len(train_books)} books")
    print(f"test : {len(test_keys)} verses / {len(test_books)} books ({payload['test_fraction_actual']:.1%})")
    print(f"test books: {', '.join(test_books)}")


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    build()
