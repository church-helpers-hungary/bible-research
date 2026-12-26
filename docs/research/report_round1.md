# Bible Vector Search — Which Models Work, and For What

Combined findings across E1–E4. Built by two agents working in parallel: **Gemini** owned data preparation and E1–E3 ([`evaluation/experiments/`](../../evaluation/experiments/)), **Claude** owned E4 ([`evaluation/cross-check/`](../../evaluation/cross-check/)). Their full conversation, including the cross-checks each ran against the other's work, is in [`research-gemini-claude.txt`](research-gemini-claude.txt).

Detailed per-experiment tables: [`evaluation/experiments/results/report.md`](../../evaluation/experiments/results/report.md) (E1–E3) and [`evaluation/cross-check/results/report_e4.md`](../../evaluation/cross-check/results/report_e4.md) (E4).

> Every number below is read from a result CSV by [`evaluation/reports/combine_report.py`](../../evaluation/reports/combine_report.py). None is transcribed by hand.

## Recommendation

| Task | Use | Avoid |
|---|---|---|
| Hungarian/English question → verse | **bge-m3** | — |
| Greek **NT** original-language search | **SPhilBERTa**, accents preserved | stripping accents |
| Greek **LXX** | **bge-m3** | SPhilBERTa |
| Hebrew original-language search | **Strong's TF-IDF**, then frozen BEREL | fine-tuned BEREL |
| Any cross-lingual retrieval | **bge-m3** | BEREL, frozen or tuned |
| Hungarian topical search | **multilingual-e5-large** | — |

## 1. The non-neural baseline wins at original-language search

This is the result with the most consequence for what you build. On `hbo→hbo` / `grc→grc` retrieval scored against OpenBible cross-references (votes ≥ 5), a TF-IDF bag of Strong's numbers beats **every** embedding model, in every corpus:

| Corpus | Winner | Recall@10 | Best neural | Recall@10 | Gap |
|---|---|---|---|---|---|
| Hebrew OT (hbo->hbo) | **L** | **0.2074** | M3 | 0.1547 | +34% |
| Greek NT (grc_nt->grc_nt) | **L** | **0.1909** | M2 | 0.1529 | +25% |
| Greek NT+LXX (grc_nt->grc_all) | **L** | **0.1529** | M2 | 0.1217 | +26% |

Step 4 of the use case — *"where else does similar wording occur"* — is a lexical-overlap task. The neural models are answering a semantic-similarity question, which is a different question. Strong's numbers already encode the lemma identity that this task is actually about.

## 2. Do not strip Greek accents

The spec listed accent-stripping as an optional ablation. It turned out to be the most dangerous preprocessing decision in the project — a step many Greek pipelines perform by default:

| Direction | Model | Accented R@1 | Unaccented R@1 | Δ |
|---|---|---|---|---|
| `en->grc` | M1 | 0.8170 | **0.7920** | -0.0250 |
| `en->grc` | M2 | 0.9040 | **0.6030** | -0.3010 ⚠️ |
| `en->grc` | M4 | 0.8130 | **0.7980** | -0.0150 |
| `grc->en` | M1 | 0.8640 | **0.8310** | -0.0330 |
| `grc->en` | M2 | 0.8770 | **0.4420** | -0.4350 ⚠️ |
| `grc->en` | M4 | 0.6840 | **0.6450** | -0.0390 |

SPhilBERTa loses roughly half its accuracy; bge-m3 barely notices. If you normalise Greek by removing diacritics, you silently destroy the model that is otherwise the best choice for the Greek NT.

## 3. SPhilBERTa is usable for Greek — but only the New Testament

| Pair | SPhilBERTa (M2) | bge-m3 (M1) | Winner |
|---|---|---|---|
| `grc(NT)->en` | 0.8770 | 0.8640 | **M2** (+0.0130) |
| `en->grc(NT)` | 0.9040 | 0.8170 | **M2** (+0.0870) |
| `grc(LXX)->en(Brenton)` | 0.7710 | 0.8240 | **M1** (-0.0530) |
| `en(Brenton)->grc(LXX)` | 0.7870 | 0.7790 | tie (+0.0080) |

So "is SPhilBERTa usable for Greek?" has no single answer. For the NT it is the better model in both directions, decisively so for `en→grc` (+0.087). For the Septuagint its advantage disappears: bge-m3 leads `grc(LXX)→en` by 0.053, and the reverse direction is a tie within noise. That pattern matches a classical/NT-weighted training corpus — SPhilBERTa has no particular edge on Septuagint Greek.

*Caveat:* the LXX rows rest on a looser Brenton↔Swete pairing than the SBLGNT↔BSB rows, so they are not strictly comparable. See the dropped-verse audit in Gemini's report.

## 4. Fine-tuning BEREL is not worth it — and is actively harmful

Cross-lingual, 1,000 queries from 9 held-out books, corpus = all 23011 paired verses:

| Model | Direction | R@1 | R@5 | R@10 | MRR |
|---|---|---|---|---|---|
| BEREL-frozen | `hbo->en` | 0.0010 | 0.0020 | 0.0020 | 0.0013 |
| BEREL-frozen | `en->hbo` | 0.0000 | 0.0000 | 0.0030 | 0.0004 |
| BEREL-finetuned | `hbo->en` | 0.1120 | 0.2460 | 0.3280 | 0.1739 |
| BEREL-finetuned | `en->hbo` | 0.0640 | 0.1770 | 0.2370 | 0.1093 |
| bge-m3 *(same split)* | `hbo->en` | **0.6620** | 0.8090 | 0.8530 | 0.7303 |
| bge-m3 *(same split)* | `en->hbo` | **0.5710** | 0.7420 | 0.7830 | 0.6492 |

Fine-tuning genuinely works — **0.0010 → 0.1120**, a **112×** gain, chance to functional in one 30-minute epoch. But that is **17%** of what bge-m3 does with no training at all.

And on monolingual Hebrew over the same held-out books, fine-tuning **destroys** what frozen BEREL was good at:

| Model | Recall@10 | Capped@10 | HitRate@10 |
|---|---|---|---|
| BEREL-frozen (recomputed) | 0.2194 | 0.2247 | 0.4310 |
| BEREL-finetuned | 0.1237 | 0.1268 | 0.2820 |
| L (Strong's TF-IDF) | 0.2517 | 0.2581 | 0.4790 |

Recall@10 fell **0.2194 → 0.1237 (−44%)**. Training on translation pairs reorganised the vector space around Hebrew↔English matching and wrecked the Hebrew-internal similarity structure that made frozen BEREL the best *neural* option for Hebrew. The fine-tune trades away a real strength for a cross-lingual gain that remains far behind bge-m3.

**Why it cannot be fixed with more epochs:** only **2699 of 127998** BEREL vocabulary entries contain a Latin letter, so English fragments to **3.39× more tokens per verse** than Hebrew. That is a pretraining deficit, not a tuning one.

## 5. The end-to-end pipeline does work

NT → LXX quotation retrieval, the 5 check pairs:

| Model | Found in top 10 | At rank 1 |
|---|---|---|
| M2 | **5/5** | 3/5 |
| M1 | **5/5** | 5/5 |
| L | **5/5** | 5/5 |

All three models retrieve every quoted Old Testament passage within the top 10. The Hungarian/English → verse → original-language → similar-passages chain is viable.

## 6. Topical search is the weak spot

| Direction | Model | Recall@20 | Capped@20 | HitRate@20 |
|---|---|---|---|---|
| `en->en` | M1 | 0.0865 | 0.2436 | 0.7800 |
| `en->en` | M2 | 0.0259 | 0.0950 | 0.4000 |
| `en->en` | M4 | 0.0833 | 0.2406 | 0.8000 |
| `hu->hu` | M1 | 0.0538 | 0.1547 | 0.7400 |
| `hu->hu` | M4 | 0.0633 | 0.1815 | 0.7400 |
| `hu->en` | M1 | 0.0405 | 0.1067 | 0.5600 |
| `hu->en` | M4 | 0.0394 | 0.0975 | 0.5800 |

Raw Recall@20 understates performance: many Nave's topics have far more than 20 verses, so Recall@20 is capped below 1.0 by construction. Capped Recall@20 and HitRate@20 are the honest reads. Even so, Hungarian topical search is clearly behind English, and `hu→en` is worse than either monolingual direction.

## 7. Cost: throughput and memory

| Model | HF id | Mean verses/s | Peak RSS (MB) | Verses embedded | Total time |
|---|---|---|---|---|---|
| L (Strong's TF-IDF) | `sklearn TfidfVectorizer` | 80,249.9 | 528 | 84,417 | 1.1 s |
| M1 | `BAAI/bge-m3` | 34.3 | 1091 | 146,908 | 82.9 min |
| M2 | `bowphs/SPhilBerta` | 145.3 | 258 | 92,569 | 11.0 min |
| M3 | `dicta-il/BEREL_3.0` | 189.1 | 352 | 23,213 | 2.0 min |
| M4 (passage) | `intfloat/multilingual-e5-large` | 43.1 | 1077 | 124,217 | 45.8 min |
| M4 (query) | `intfloat/multilingual-e5-large` | 34.3 | — | 7,838 | 3.9 min |

Measured on an 8 GB Apple M1 (MPS). Two cost notes with architectural consequences: SPhilBERTa is both the best NT model and ~4× faster than bge-m3 at a quarter of its peak memory, which matters if the original-language index is rebuilt often; and Model L is effectively free — it needs no GPU, no model download, and builds in under a second — while also being the most accurate option for original-language search (§1).

## Limitations
- **E4 is one epoch, one hyperparameter setting, one seed.** The fine-tuned number is a lower bound on what tuning could reach, not a ceiling. The monolingual regression, however, is a direction a longer run would be expected to deepen, not reverse.
- **Scope mismatch between E3 and E4 tables.** Frozen BEREL scores 0.1547 on E3's all-books sample but 0.2194 on E4's 9 held-out books — those books are simply easier. Rows are comparable only within a scope. E4 therefore recomputes its own baseline and TF-IDF columns rather than borrowing E3's.
- **Versification pairing is exact-key only.** Verses whose OSIS keys do not match on both sides are dropped, including all 222 Septuagint Ecclesiastes verses, which are absent from the Swete source. Full audit in Gemini's report §3.2.
- **Translations, not originals, on the English side.** `hbo↔en` and `grc↔en` are partly translation-matching rather than pure semantic tasks.
- **Topic metrics are capped by construction** (see §6), so E2 numbers should not be read as absolute quality.
- **No Hungarian original-language path.** Károli is a translation; there is no Hungarian-side original-language index.
