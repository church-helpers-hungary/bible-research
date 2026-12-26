# 2. Chunking

A verse is often too short to carry its meaning, and a whole section is too long to point at an answer. So each text is cut at three levels.

| Level | Rule | RK2011 chunks |
|---|---|---|
| verse | one verse | 31,102 |
| window | 3 verses, moving 2 at a time, never across a section border | 15,119 |
| section (pericope) | the translation's own section with its heading | 9,562 |

Sections over 409 tokens (80 % of a 512-token model limit) are cut at verse borders into parts of about 200 tokens. Neighbouring parts share
one verse, and each part repeats the heading.

Section borders come from the edition itself: headings in RK2011 and BSB, paragraph breaks in SBLGNT, and the *petuhot* and *setumot* marks in
the Hebrew text.

```mermaid
flowchart LR
  V[verses] --> P[group into sections]
  P --> A[verse chunks]
  P --> B[window chunks<br/>3 verses, step 2]
  P --> C[section chunks<br/>split above 409 tokens]
```

Code: [`evaluation/experiments/data/build_chunks.py`](../../evaluation/experiments/data/build_chunks.py).

## What we learned

- **No single level wins.** Verses answer narrow questions, windows and sections answer broad ones. See [evaluation](04-evaluation.md).
- **Sections alone are always worse** for finding verses: they lost all 21 model and corpus combinations on 50 topics.
- **Do not put the reference in the text.** `Book 3:16 — text` makes verses cluster by book and cuts cross-book recall by 21–46 %.
- **Count tokens with the model's own tokenizer.** The number of section chunks then differs per model, so a chunk file must never be paired with
  another model's vectors. The evaluation code stops if the counts disagree.

Next: [vectorizing](03-vectorizing.md)
