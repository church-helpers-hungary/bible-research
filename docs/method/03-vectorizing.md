# 3. Vectorizing

## The model

Seven configurations were tested on real questions. **`BAAI/bge-m3`** (1024 dimensions) was chosen. It is not the most accurate, but it runs hosted on Cloudflare
Workers AI, so a search needs no GPU. Qwen3-Embedding-8B scored higher and needs 17 GB of GPU memory.

| Model | Hungarian question → RK2011, Recall@10 | Hosted where we need it |
|---|---|---|
| bge-m3 | 0.407 | yes |
| multilingual-e5-large | 0.399 | not used |
| Qwen3-Embedding-0.6B | 0.210 | not used |
| Qwen3-Embedding-4B | 0.415 | no |
| Qwen3-Embedding-8B | **0.507** | no |

(Round 2, 100 questions, each model's best variant. [Full table](../research/report_round2.md).)

## The GPU job

Nothing heavy runs on a laptop. A script rents a GPU server, runs the job and destroys the server on every exit path, including failure and Ctrl-C.

```mermaid
sequenceDiagram
  participant M as Laptop
  participant U as UpCloud L40S
  M->>U: tofu apply
  M->>U: rsync chunks (never the models)
  U->>U: pull model at a pinned revision, embed
  U->>M: vectors + manifest.sha256
  M->>M: verify checksums
  M->>U: tofu destroy (also in a trap)
```

| Job | Chunks | Time |
|---|---|---|
| Round 2: 6 corpora, 7 models | 982,371 | 55.5 GPU minutes |
| Sermons | 142,163 | 294 s embedding, 499 s in total |

Code: [`evaluation/experiments/infra/run.sh`](../../evaluation/experiments/infra/run.sh), [`evaluation/experiments/src/embed.py`](../../evaluation/experiments/src/embed.py), [`pipeline/sermons-gpu/`](../../pipeline/sermons-gpu/).

## Two rules that prevent silent errors

1. **Document and query vectors must come from the same model in the same space.** Vectors made on the GPU and by Workers AI agree with a mean cosine of
   1.000167.
2. **One index per model, text and level**, each with a `meta.json` that records the revision, dimensions and query prefix.

## What gets a vector

| Index | Items | Where |
|---|---|---|
| Bible text, 3 levels, RK2011 and BSB | 108,289 | Qdrant `bible_bge_m3_1024` |
| Titles: 339 named passages and all section headings | 11,964 | the same collection, `level = "title"` |
| People, places, groups, events (two vectors each) | 4,760 | Neo4j |
| Sermon passages | 142,163 | Qdrant `sermons_bge_m3_1024` |

**Titles** exist because "Jézus hegyi beszéde" is a name, not a sentence in the text. Without them, Matthew 5 came 9th. With them, 98 % of 50 named-passage questions
put the right passage first, up from 42 %. The curated list is [`pipeline/graph/named_passages.txt`](../../pipeline/graph/named_passages.txt).

**Two vectors per person** exist because a long description hides the one line that matters. Averaging the full text and the one-line description finds the right
person in the first three for 90 % of questions like "aki elárulta Jézust".

## Search exactly, not approximately

Qdrant's approximate index returned the same top 10 as an exact scan for only 25 of 198 questions. With about 120,000 points an exact scan takes about 270 ms, so
every Bible query is exact.

Next: [evaluation](04-evaluation.md)
