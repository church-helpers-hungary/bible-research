# 5. Word mapping: from a Hungarian word to the Greek or Hebrew

Tap *elmédből* in Mark 12:30 and the app should open διάνοια, "mind". No free Hungarian Bible has Strong's numbers, so the links had to be computed.

```mermaid
flowchart TD
  hu[Hungarian or KJV verse] --> N[Neural candidate<br/>LaBSE layer 8, matched to BSB words]
  bsb[BSB verse with its own tags] --> N
  hu --> S[Statistical candidate<br/>IBM Model 1, both directions]
  or[Greek / Hebrew tokens] --> S
  N --> D{combine}
  S --> D
  D -- both agree --> H[0.80–0.99]
  D -- only one is sure --> M[0.55–0.75]
  D -- they disagree --> L[0.40–0.55]
  D -- neither is sure --> X[no link]
```

- **Two independent methods.** The neural one goes through English. The statistical one is trained on the whole Bible, directly between word stems and Strong's
  numbers. When both name the same word, the link is strong.
- **The encoder was chosen by measurement.** LaBSE layer 8 agreed with confident statistical links in 0.896 of cases, against 0.821 for the best XLM-R layer.
- **Function words** (`az`, `és`, `the`) are linked only when both methods agree.
- The BSB needs no guessing: it ships with its own tags.

## Result

| Translation | Words | Linked | Both methods agree |
|---|---|---|---|
| BSB | 727,068 | 98.7 % (own tags) | – |
| RK2011 | 553,594 | 63.7 % | 53.6 % |
| Károli 1908 | 596,937 | 59.5 % | 50.4 % |
| KJV | 791,690 | 49.8 % | 44.6 % |

Unlinked words are mostly articles and conjunctions: in RK2011, 86 % of words with five or more letters have a link. The job took 154 seconds on a rented GPU.

The reader shows a link only from confidence 0.8. A weaker link to a name is accepted when the verse is known to mention that person or place, which brought back 9,455 name links.

**Not known:** there is no hand-checked Hungarian gold set, so the true accuracy is unmeasured. The statistical half alone reaches 86 %, 92 % and 96 % precision at score thresholds
0.3, 0.5 and 0.8 against the BSB's real tags.

## The first version was wrong

It took the first matching English word instead of the best one, so *elmédből* ("from your mind") was linked to σύ, "you". A reader noticed. The pipeline was
rewritten, not patched: [work log](../worklogs/WORKLOG_2026-11-10_word_alignment_fix.md).

## Old and New Testament words

The Septuagint shows which Greek word translated which Hebrew one. Abbott-Smith's lexicon lists these, and `build_word_links.py` turns them into 2,862 Greek–Hebrew pairs, 1,109 of them marked uncertain
([`word_links.csv`](../../pipeline/v2db/out/word_links.csv)).

| Step | Script |
|---|---|
| Prepare verses and tokens | [`pipeline/alignment-gpu/prepare_input.py`](../../pipeline/alignment-gpu/prepare_input.py) |
| Compute candidates on the GPU | [`pipeline/alignment-gpu/align_gpu.py`](../../pipeline/alignment-gpu/align_gpu.py) |
| Combine and store | [`pipeline/v2db/apply_alignments.py`](../../pipeline/v2db/apply_alignments.py) |
| Accept links confirmed by a name | [`pipeline/v2db/confirm_name_links.py`](../../pipeline/v2db/confirm_name_links.py) |
| Greek–Hebrew pairs | [`pipeline/v2db/build_word_links.py`](../../pipeline/v2db/build_word_links.py) |

Next: [lexicon and translation](06-lexicon-and-translation.md)
