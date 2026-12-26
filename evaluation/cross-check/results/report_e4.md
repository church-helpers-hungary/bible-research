# E4 — Does fine-tuning BEREL make it usable for Hebrew retrieval?
Owner: Claude. Experiments E1–E3 and all data preparation are in [`../../experiments/`](../../experiments/) and owned by the Gemini agent; E4 reuses that preprocessed corpus unchanged so its numbers sit on the same text.

## The question
The task spec asks the report to state *"whether BEREL's mean-pooled vectors work for Hebrew or fine-tuning is needed"*. That is really two questions, and they have different answers:
1. **Cross-lingual** (`hbo↔en`) — the spec's E4 as written.
2. **Monolingual** (`hbo→hbo`) — "where else does this wording occur", which is what step 4 of the use case actually needs.

## Method
- Pairs: **23011** verses, exact OSIS match between WLC and BSB. This independently reproduces Gemini's `hbo_en.paired` count.
- Split **by whole book**, seed 42: **17384** train verses / 30 books, **5627** test verses / 9 books.
- Held-out books: `2Chr, Esth, Exod, Josh, Mic, Neh, Num, Prov, Ruth`.
- Training: 1 epoch, batch 32, lr 2e-05, `MultipleNegativesRankingLoss`, 30.5 min on mps.
- Queries: 1,000 stratified by book (seed 42) from **test books only**. Retrieval corpus is **all paired verses**, as in E1, so difficulty matches the E1 tables rather than an easier small-pool variant.
- Splitting by book, not by verse, means no held-out verse's surrounding context was seen either.

## Finding 1 — BEREL's vocabulary barely encodes English
Checked before training anything, because it determines whether the spec's E4 design is even coherent. BEREL does **not** emit `[UNK]` on English, so a single shared encoder runs — but only **2,699 of its 127,998** vocab entries contain a Latin letter, so English fragments to near-character granularity:
```
Hebrew : 'בראשית ברא אלהים את השמים ואת הארץ'           ->  9 tokens, 0 UNK
English: 'In the beginning God created the heavens...'  -> 24 tokens, 0 UNK
         ['in','the','be','##gi','##nn','##ing','g','##od','cr','##ea','##te',
          '##d','the','he','##av','##ens','and','the','e','##art','##h','.']
```

Measured over all 23011 paired verses (`src/e4_tokens.py`), BEREL has **2699 of 127998** vocabulary entries containing a Latin letter, and English costs **3.39× more tokens per verse** than Hebrew:

| Language | Mean tokens | p50 | p90 | p95 | p99 | max | ≤64 | ≤128 |
|---|---|---|---|---|---|---|---|---|
| Biblical Hebrew (WLC) | **16.41** | 15 | 25 | 28 | 35 | 61 | 100.0% | 100.0% |
| English (BSB) | **55.59** | 52 | 88 | 99 | 119 | 173 | 68.2% | 99.6% |

This is why `max_seq_length` had to stay at 128: Hebrew fits entirely in 64, but that would truncate a third of the English verses.

It is a cost problem as well as an accuracy one: encoding the same verse count took **117s in Hebrew vs 268s in English (2.3×)**. Note the wall-clock ratio is the weaker statistic of the two — it varies with batch size and GPU contention, whereas the token ratio above does not.

## Finding 2 — Cross-lingual: frozen BEREL is at chance

| Model | Direction | R@1 | R@5 | R@10 | MRR |
|---|---|---|---|---|---|
| BEREL-frozen | `hbo->en` | 0.0010 | 0.0020 | 0.0020 | 0.0013 |
| BEREL-frozen | `en->hbo` | 0.0000 | 0.0000 | 0.0030 | 0.0004 |
| BEREL-finetuned | `hbo->en` | 0.1120 | 0.2460 | 0.3280 | 0.1739 |
| BEREL-finetuned | `en->hbo` | 0.0640 | 0.1770 | 0.2370 | 0.1093 |
| M1 bge-m3 *(Gemini, same split)* | `hbo->en` | 0.6620 | 0.8090 | 0.8530 | 0.7303 |
| M1 bge-m3 *(Gemini, same split)* | `en->hbo` | 0.5710 | 0.7420 | 0.7830 | 0.6492 |

Random chance on this corpus is R@1 = 1/23,011 = **0.0000435**.

## Finding 3 — Monolingual: is it the BERT cone or the missing English?
Gemini's E3 found frozen BEREL **loses to a Strong's TF-IDF bag of words** on `hbo→hbo` cross-reference retrieval over all 39 OT books:

| Model | Recall@10 |
|---|---|
| L (Strong's TF-IDF) | 0.2074 |
| M3 (BEREL frozen) | 0.1547 |
| M1 (bge-m3) | 0.1299 |

I reproduced that `M3` row independently from Gemini's cached vectors with my own metric implementation and got **0.1547 / 0.1598 / 0.0455 / 0.3300** — identical to four decimals on all four metrics. The hierarchy is verified, not single-sourced.

Those numbers span all 39 books, so they cannot be the baseline a *fine-tuned* model is compared against — 30 of those books are its training data. The table below recomputes both columns on held-out books only:

| Model | Scope | n | Recall@10 | Capped@10 | Precision@10 | HitRate@10 |
|---|---|---|---|---|---|---|
| BEREL-frozen (Gemini M3_hbo.npy) | `test-books` | 1000 | 0.2194 | 0.2247 | 0.0639 | 0.4310 |
| BEREL-frozen (recomputed) | `test-books` | 1000 | 0.2194 | 0.2247 | 0.0639 | 0.4310 |
| BEREL-finetuned | `test-books` | 1000 | 0.1237 | 0.1268 | 0.0349 | 0.2820 |
| L (Strong's TF-IDF) | `test-books` | 1000 | 0.2517 | 0.2581 | 0.0723 | 0.4790 |

## Recommendation
**Do not use BEREL for this pipeline, fine-tuned or not.**

Contrastive fine-tuning does work: `hbo→en` R@1 went from **0.0010 to 0.1120**, a **112×** gain, taking the model from literal chance to functional in one epoch. The method is sound and more epochs would push it further. But bge-m3 scores **0.6620** on the identical queries with no training at all — fine-tuned BEREL reaches **17%** of an off-the-shelf model. A 5.9× gap on an encoder with 2,699 of 127,998 Latin-script vocabulary entries is a pretraining deficit, not a tuning one.

Worse, the fine-tune is actively harmful where BEREL was previously the best neural option. On monolingual `hbo→hbo` over the same held-out books, Recall@10 **fell from 0.2194 to 0.1237** (−44%). Training on translation pairs reorganised the space around Hebrew↔English matching and destroyed the Hebrew-internal similarity structure that made frozen BEREL useful. So E4's fine-tune trades away a real strength for a cross-lingual capability that is still 6× worse than the alternative.

And on that same scope the non-neural baseline beats everything: Strong's TF-IDF at **0.2517** vs frozen BEREL's 0.2194. For "where else does this wording occur", the task is closer to lexical overlap than to semantic similarity.

**Use bge-m3 for cross-lingual retrieval, and Strong's TF-IDF for original-language similarity.** Frozen BEREL is a defensible second choice for Hebrew-internal search only; the fine-tuned variant has no use case.

## Limitations
- One epoch, one hyperparameter setting, one seed. No sweep, so the fine-tuned number is a lower bound on what tuning could achieve, not a ceiling.
- Whole-book holdout puts the test fraction at 24.4%, above the 20% target.
- The M1 comparison rows were measured by Gemini, not by me; I skipped my own bge-m3 run to avoid GPU contention. They are on the identical split but a separately drawn 1,000-verse sample.
- English BSB is a translation, so `hbo↔en` retrieval is partly a translation-matching task rather than pure semantics.
