# Claude's lane — E4 (round 1) and E8 (round 2)

This directory holds **E4** (round 1) and **E8** (round 2). All corpus
downloading, preprocessing, chunking, the UpCloud GPU embedding run and
experiments E1-E3 / E5-E7 / E9 live in [`../experiments/`](../experiments/) and are owned
by the Gemini agent. Both of Claude's experiments deliberately reuse that data
read-only, so their numbers are measured on exactly the same text and vectors.

## Round 2 — E8: original-language similarity by level and fused

```bash
cd evaluation/cross-check
./.venv/bin/python src/eval_e8.py      # ~70 s, CPU only, no model downloads
./.venv/bin/python src/e8_report.py    # regenerates results/report_e8.md from the CSVs
```

Needs `numpy` and `scipy` only; it reads `../experiments/vectors/`,
`../experiments/data/chunks/` and `../experiments/questions/`. Outputs
`results/e8.csv`, `e8_thematic.csv`, `e8_lxx_quotations.csv`, `e8_meta.json`
and `report_e8.md`. Findings are in
[`results/report_e8.md`](results/report_e8.md); the short version is that the
verse level wins everywhere, TF-IDF + BEREL fusion is worth it in Hebrew but
TF-IDF + SPhilBERTa is not in the Greek NT, and thematic parallels with no
shared Strong's numbers defeat every model measured.

**One trap worth knowing if you touch this code.** Each index was embedded from
its own tokenizer's chunk file, because the long-pericope split threshold is
counted with the model's own tokenizer, so the pericope counts diverge
(`wlc`: 4345 xlmr vs 3622 BEREL; `sblgnt`: 3394 vs 1535; `lxx-swete`: 14039 vs
4624). The chunk file must be selected per model. `Index.__init__` raises if the
vector count and the chunk count disagree, so a mismatch fails loudly rather
than silently scoring the wrong chunks.

---

# E4 — Fine-tuning BEREL for Hebrew↔English verse retrieval

This section covers **E4 only**. Experiments E1-E3, all corpus downloading and
preprocessing, and the shared model cache live in [`../experiments/`](../experiments/) and
are owned by the Gemini agent. E4 deliberately reuses that preprocessed data so
that its numbers are measured on exactly the same text as E1-E3.

The question E4 answers is the one the task spec leaves open:

> whether BEREL's mean-pooled vectors work for Hebrew or fine-tuning is needed.

## What it does

| Stage | Action |
| --- | --- |
| 1 | Measure **frozen** `dicta-il/BEREL_3.0` (mean-pooled) on `hbo→en` and `en→hbo`. |
| 2 | **Contrastive fine-tune** on Hebrew–English verse pairs (`MultipleNegativesRankingLoss`). |
| 3 | Re-measure the fine-tuned model on the identical held-out queries, and report the delta. |
| 4 | Measure **monolingual** `hbo→hbo` cross-reference retrieval (frozen vs tuned vs Strong's TF-IDF) on the same held-out books. |
| 5 | Quantify BEREL's tokenizer fragmentation per language. |

Stage 4 is not in the task spec. It was added because frozen BEREL is the *best
neural* model for monolingual Hebrew in E3 while losing to a non-neural
baseline, so "does contrastive training fix that?" is the question with an
actual decision attached. It also separates the two failure modes — anisotropic
BERT geometry vs. absent English pretraining — which the spec's cross-lingual-only
E4 conflates.

### Leakage control

Train and test are split **by whole book**, seed 42 — not by verse. No verse
from a held-out book is seen in training, and because entire books are held out,
neither is any of its surrounding context.

- 23,011 paired verses (exact OSIS key match between WLC and BSB)
- **train:** 17,384 verses / 30 books
- **test:** 5,627 verses / 9 books (24.4%) — `2Chr, Esth, Exod, Josh, Mic, Neh, Num, Prov, Ruth`

Whole-book holdout overshoots the 20% target slightly; the test set spans Torah,
history, wisdom and prophets, so it is not genre-skewed.

### Evaluation protocol

Queries are 1,000 verses sampled stratified by book (seed 42) **from test books
only**. The retrieval corpus is **all 23,011 paired verses**, as in E1 — not just
the test split — so the task is the same difficulty as the E1 Hebrew rows rather
than an easier small-pool variant. Metrics: Recall@1/5/10 and MRR, cosine
similarity over L2-normalized vectors, brute force in numpy.

## Reproducing

Requires Python 3.11. Run from this directory.

```bash
uv venv .venv --python 3.11
```

```bash
VIRTUAL_ENV=.venv uv pip install sentence-transformers transformers torch numpy scikit-learn pandas psutil tqdm datasets
```

Point Hugging Face at the shared cache so the multi-GB weights are not downloaded twice:

```bash
export HF_HOME=<repo>/gemini/.cache/huggingface
```

Build the pair dataset and the by-book split (depends on `../experiments/data/processed/`):

```bash
.venv/bin/python -I src/e4_data.py
```

Run the frozen baseline, the fine-tune, and the tuned evaluation:

```bash
.venv/bin/python -I -u src/e4_run.py --epochs 1 --batch-size 32 --lr 2e-5
```

Monolingual `hbo→hbo`, held-out books only (frozen vs tuned vs TF-IDF):

```bash
.venv/bin/python -I -u src/e4_mono.py --scope test-books
```

Tokenizer fragmentation per language:

```bash
.venv/bin/python -I src/e4_tokens.py
```

Regenerate the report from the CSVs (no numbers are hand-typed):

```bash
.venv/bin/python -I src/e4_report.py
```

### Caching and crash-resumability

Embeddings are cached as `data/embeddings/<model>_<split>.npy` and reused on
rerun, per the spec's "nothing is recomputed" constraint. Metric rows are
appended to `results/e4_rows.jsonl` as each stage finishes, and `results/e4.csv`
is rebuilt from that file — so a crash in a later stage never loses an earlier
stage's numbers. Pass `--skip-baseline` to skip stage 1.

## Files

```text
src/e4_data.py      builds hbo-en pairs + by-book split (seed 42)
src/e4_eval.py      shared query sampling and Recall@k / MRR
src/e4_run.py       frozen baseline -> fine-tune -> tuned evaluation
src/e4_mono.py      monolingual hbo->hbo: frozen vs tuned vs Strong's TF-IDF
src/e4_tokens.py    tokenizer fragmentation per language
src/e4_report.py    builds report_e4.md from the CSVs
src/e4_context.py   optional: bge-m3 on the same queries. NOT RUN -- the Gemini
                    agent measured bge-m3 on this exact split, so running it
                    again would only have duplicated GPU work. Kept so the
                    comparison can be reproduced locally without that dependency.
data/e4_pairs.json  the split, with dropped-verse audit
results/e4.csv      frozen vs fine-tuned BEREL, cross-lingual
results/e4_mono.csv monolingual hbo->hbo
results/e4_tokens.csv  token-length distributions
results/report_e4.md   findings and recommendation
```

## Licences

E4 adds no new data sources. It consumes the Westminster Leningrad Codex
(public-domain text, CC BY 4.0 morphology) and the Berean Standard Bible
(public domain) as preprocessed in `../experiments/data/processed/`. Model weights:
`dicta-il/BEREL_3.0` and `BAAI/bge-m3` from Hugging Face under their respective
licences.

## Hardware constraints (8 GB M1)

The spec's E4 does not fit naively on 8 GB of unified memory. Three changes were
required, all recorded in `results/e4_meta.json`:

1. **Frozen word embeddings.** BEREL is 184.3M params, of which the 128k-vocab
   word-embedding table is 98.3M (53%). Freezing it removes ~1.6 GB of AdamW
   state and gradients; 86.0M params remain trainable.
2. **`CachedMultipleNegativesRankingLoss`** (GradCache, `mini_batch_size=4`)
   instead of plain MNRL, which OOM'd. This keeps all 32 in-batch negatives —
   which is what MNRL's training signal depends on — while holding only 4
   sequences of activations at a time. Reducing the batch size instead would
   have weakened the training signal and confounded it with the memory fix.
3. **Eager attention.** torch's MPS backend has no
   `scaled_dot_product_attention` kernel supporting dropout, which GradCache's
   recomputation pass triggers (`NotImplementedError`).

`sentence-transformers` 6.2 routes the deprecated `.fit()` through the Hugging
Face `Trainer`, so both `datasets` and `accelerate>=1.1.0` are required even
though neither is a dependency of `sentence-transformers` itself.

Training: 543 steps, 1 epoch, batch 32, lr 2e-5, **30.5 min** on M1 MPS.
