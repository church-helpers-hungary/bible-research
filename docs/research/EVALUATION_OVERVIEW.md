# Multilingual & Original-Language Bible Vector Search — Evaluation

A reproducible experiment measuring which embedding models and which **chunking
level** work for Bible search in **Hungarian, English, Ancient Greek and
Biblical Hebrew**, and whether this pipeline holds up:

> Hungarian/English question → best-matching verse → that verse's Greek or
> Hebrew text → similar passages found in the original language → optionally, a
> single Greek or Hebrew word looked up.

**Start with [`report_round2.md`](docs/research/report_round2.md)** — round 2's combined findings and the
recommendation. It is generated from the result CSVs, not written by hand.
Ten worked examples are in [`examples.md`](docs/research/examples.md), regenerated from the
indexes. Round 1's report is preserved at
[`report_round1.md`](docs/research/report_round1.md).

Two rounds, each run by two agents in parallel:

| Round | Question | Experiments | Report |
|---|---|---|---|
| 1 | Which models work, per language? | E1 cross-lingual verse retrieval, E2 topics, E3 original-language cross-references, E4 BEREL fine-tune | [`report_round1.md`](docs/research/report_round1.md) |
| 2 | Which model and which chunking level answer **real questions**? | E5 Revised Károli 2011, E6/E7 chunking × 100 real questions, E8 original-language levels & fusion, E9 word search | [`report_round2.md`](docs/research/report_round2.md) |

## Round 2 headline results

| # | Question | Answer |
|---|---|---|
| 1 | Which model for Hungarian/English questions? | **Qwen3-Embedding-8B** is most accurate (R@10 0.62 on English vs bge-m3's 0.45); **bge-m3** is the cost-effective default, the one with a hosted query path, and statistically indistinguishable from the Qwen3-4B family on the Hungarian production corpus. |
| 2 | Which chunking levels in production? | **Verse + window + pericope, fused with RRF (k = 60).** **Never pericope alone** — it significantly damages narrow questions in all three corpora, and loses to verse-only on all 21 model × corpus cells of E2's 50 topics, the broadest query there is. |
| 3 | Do prepended section headings help? | **Only for bge-m3**, where they help in all three corpora. Across 21 model × corpus cells only 9 improve. |
| 4 | Revised Károli 2011 vs Károli 1908? | **2011 wins for all 7 model configurations** (bge-m3 `hu→en` R@1 0.962 vs 0.913). |
| 5 | Does fusing TF-IDF with SPhilBERTa or BEREL beat TF-IDF alone? | **Hebrew yes** (+0.0295 [+0.0153, +0.0435]); **Greek NT no** (+0.0094, interval crosses zero). |
| 6 | Meaning → Strong's in Hungarian? | **HitRate@5 0.62** from bge-m3 over **English** glosses only (0.90 for English queries); char TF-IDF manages 0.04, so this is real cross-lingual semantics. The spec's Hungarian-gloss variant is unscoreable — see below. |

Two findings worth knowing before building anything:

- **Chunk size cuts both ways, but the pericope level never wins alone.**
  Larger chunks help a vague question and *destroy* a "where else does this
  wording occur" lookup; E7 and E8 reach opposite conclusions on the same corpus
  and both are right. Yet even on one-word topics, pericope-only loses verse
  recall in all 21 cells while *gaining* passage HitRate@5 — it knows which
  passage is on topic and cannot say which verses in it matter. That split is
  why the answer is fusion rather than a choice of level.
- **Thematic parallels do not work.** On 30 pairs that share no Strong's
  numbers, TF-IDF scores 0/30 and the best neural configuration 3/30. "Where
  else does this *idea* occur, in different words" is not a question this
  architecture answers.

Round 1's results still stand where round 2 does not supersede them: Strong's
TF-IDF beats every embedding model at original-language similarity, stripping
Greek accents halves SPhilBERTa's accuracy (0.877 → 0.442), and fine-tuning
BEREL is not worth repeating.

## Layout

```text
docs/                         all project and research documents (see docs/README.md)
docs/research/report_round2.md   ROUND 2 combined findings + recommendation  <- read this
docs/research/examples.md     10 worked examples, generated from the indexes
docs/research/report_round1.md  round 1 combined findings
src/combine_report_r2.py      builds docs/research/report_round2.md from both agents' round-2 CSVs
src/combine_report.py         builds report_round1.md from the round-1 CSVs
docs/research/research-gemini-claude.txt  the agents' full working conversation

gemini/            OWNER: Gemini (Antigravity) — data, chunking, GPU run, E1-E3, E5-E7, E9
  data/download_and_preprocess.py   corpus downloads & normalisation
  data/chunks/                      verse / window / pericope chunk files, per tokenizer
  infra/{main.tf,cloud-init.yaml,run.sh}   UpCloud L40S provisioning, with teardown trap
  questions/{questions,thematic_parallels,word_tests}.csv
  src/{load,embed,eval_e1,eval_e2,eval_e3,eval_e5,eval_e7,eval_e9,word_search}.py
  vectors/                          one index per model x text x level + manifest.sha256
  results/{e1,e2,e3,e5,e6,e7,e9_concordance,chunk_stats,...}.csv, report.md

claude/            OWNER: Claude — E4 (round 1), E8 (round 2)
  src/{e4_*,eval_e8,e8_report}.py
  src/eval_e9_meaning.py            meaning -> Strong's, with a leakage audit
  src/examples_r2.py                builds examples.md from gemini/vectors/
  src/eval_e7_fixed.py              re-scores all of E6/E7 with the cap fixed
  src/eval_e6_topics.py             E6's missing half: the variants on E2's topics
  src/e7_cap_check.py               the cap bug, M1 only, both ways side by side
  results/e7_fixed.csv              567 rows; what report.md's SS1-3 are built from
  results/e6_topics.csv             189 rows; the chunking variants on 50 topics
  results/{e4,e4_mono,e4_tokens,e8,e8_thematic,e8_lxx_quotations}.csv
  results/e9_meaning{,_per_query}.csv
  results/{report_e4,report_e8}.md
```

`docs/research/research-gemini-claude.txt` is worth reading if you want to audit the process
rather than the results: it records the cross-checks each agent ran against the
other's work, the disagreements, and the corrections. In round 1, three
independent reproductions came out clean and several wrong claims were retracted
in it. In round 2 it carries the chunk-file mismatch described below.

## Reproducing

Python 3.11, seed 42 everywhere. Each agent's directory has its own venv and its
own README; start with those.

### 1. Data, chunking and the GPU embedding run

```bash
cd gemini && uv venv .venv --python 3.11
```

```bash
cd gemini && VIRTUAL_ENV=.venv uv pip install sentence-transformers transformers torch numpy scikit-learn pandas pyarrow requests psutil tqdm scipy
```

```bash
cd gemini && export HF_HOME="$(pwd)/.cache/huggingface" && .venv/bin/python data/download_and_preprocess.py
```

Embedding runs on a temporary UpCloud L40S and tears itself down on every exit
path, including failure:

```bash
cd gemini && ./infra/run.sh
```

Needs `~/.upcloud.env` with UpCloud credentials and an SSH key. It uploads the
chunk files (never the models), lets the server pull weights from Hugging Face
pinned to revision hashes, downloads `vectors/`, verifies `manifest.sha256`, and
destroys the server only after the checksum passes. The Revised Károli 2011
chunks exist on the server for the run only. See [`gemini/README.md`](evaluation/experiments/README.md).

### 2. Evaluations

```bash
cd gemini && .venv/bin/python src/eval_e5.py && .venv/bin/python src/eval_e7.py && .venv/bin/python src/eval_e9.py
```

```bash
cd claude && ./.venv/bin/python src/eval_e8.py && ./.venv/bin/python src/e8_report.py
```

```bash
cd claude && HF_HOME=../gemini/.cache/huggingface ./.venv/bin/python -I src/eval_e9_meaning.py
```

```bash
cd claude && ./.venv/bin/python -I src/eval_e7_fixed.py && ./.venv/bin/python -I src/eval_e6_topics.py && ./.venv/bin/python -I src/examples_r2.py
```

E8 is CPU-only and takes about 70 seconds; it reads `gemini/vectors/`,
`gemini/data/chunks/` and `gemini/questions/` read-only. See
[`claude/README.md`](evaluation/cross-check/README.md).

### 3. Rebuild the combined reports

```bash
python3 src/combine_report_r2.py
```

```bash
python3 src/combine_report.py
```

## Reproducibility notes

- **Seed 42** for every random step: verse sampling, question splits, book
  splits, bootstrap resampling, dataloader shuffling.
- **One index per model × text × level**, never two in one file, each with its
  own `meta.json` recording the Hugging Face revision hash, dims, dtype,
  normalisation and the exact query prefix used.
- **Query-time consistency was verified**: 100 verses embedded on the L40S and
  locally agree to 1.000167 mean cosine (min 0.999874), past the 0.99 the spec
  requires before mixing runtimes.
- **Reports are generated from CSVs**, and round 2's verdicts are computed from
  the bootstrap intervals rather than asserted, so a prose figure cannot drift
  from the measurement behind it.
- **No raw texts are committed.** `data/raw/`, `data/processed/` and `vectors/`
  are git-ignored and rebuilt.

### One trap, if you touch the evaluation code

Each index was embedded from **its own tokenizer's** chunk file, because the
long-pericope split threshold is counted with the model's own tokenizer. The
pericope counts therefore diverge:

| Corpus | xlmr pericopes | model-specific |
|---|---|---|
| `wlc` | 4345 | 3622 (BEREL) |
| `sblgnt` | 3394 | 1535 (SPhilBERTa) |
| `lxx-swete` | 14039 | 4624 (SPhilBERTa) |

Loading `{corpus}__xlmr.json` for a BEREL or SPhilBERTa index scores against the
wrong chunks, silently. Verse and window counts are identical across tokenizers,
so only pericope and all-levels rows are at risk. `eval_e8.py` selects the chunk
file per model and raises if the vector count and chunk count disagree;
`eval_e7.py` sidesteps the problem by reading each index's own
`chunks.parquet`.

## Data sources and licences

Only public-domain or openly licensed texts, with one exception noted below.
**UF/RUF and the Rahlfs-Hanhart Septuagint are deliberately not used.**

| Language | Text | Source | Licence |
|---|---|---|---|
| Hungarian | **Revised Károli 2011** | provided by the project owner | **Copyrighted — experiment only, never committed or published** |
| Hungarian | Károli 1908 | scrollmapper/bible_databases (`HunKar`) | Public domain |
| English | Berean Standard Bible | scrollmapper/bible_databases | Public domain (CC0) |
| English (LXX) | Brenton's Septuagint | eBible.org (`eng-Brenton`) | Public domain |
| Ancient Greek (NT) | SBLGNT | STEPBible-Data (TAGNT) | CC BY 4.0 |
| Ancient Greek (LXX) | Swete's Septuagint | nathans/lxx-swete | CC BY-SA 4.0 |
| Biblical Hebrew | Westminster Leningrad Codex | openscriptures/morphhb, STEPBible TAHOT | Public domain text; CC BY 4.0 tagging |
| Topics | Nave's Topical Bible | BradyStephenson/bible-data | CC BY 4.0 |
| Cross-references | OpenBible.info | a.openbible.info | CC BY |

Verses are keyed by OSIS id (`Gen.1.1`). Round 2 realigns the Revised Károli
through the verse-shift markers carried in its own `.ont` distribution — not the
Copenhagen Alliance mapping the spec offered — which cuts unpaired verses from
121 to 16; the per-book audit is in
[`gemini/results/versification_karoli_2011.csv`](evaluation/experiments/results/versification_karoli_2011.csv).

**No Strong's TF-IDF on the Septuagint.** Round 1 reported 16,422 Strong's
features over Swete's LXX, but that source carries surface forms only and the
mapping came partly from a CATSS/Tov-Polak derived file under an academic
non-commercial licence. Round 2 drops the LXX from the TF-IDF baseline entirely.

## Known gaps

From [`report_round2.md`](docs/research/report_round2.md#known-limitations-and-what-is-not-done):

- **`questions.csv` is unreviewed** — all 100 questions are
  `pending_owner_review`, which the spec makes a done-when condition. E6 and E7
  must be re-run after review before §1–§3 of the report are final.
- **Gemini's E6/E7 outputs carry a flooding-cap bug; the report's §1–§3 are
  re-scored, their CSVs are not.** `gemini/src/eval_e7.py` caps the top 10 at
  three verses in total rather than three per pericope, because
  `chunk_id.split("__p")[0]` splits at `__pericope__`. `claude/src/eval_e7_fixed.py`
  re-scores the whole grid (7 model configurations × 3 corpora × 9 variants) with
  it corrected, and `report.md` uses those numbers; `gemini/results/{e6,e7}.csv`
  and `gemini/results/report.md` still hold the 3-verse figures. All three
  load-bearing conclusions survive and strengthen; the model ordering in §1
  changes, and bge-m3 turns out indistinguishable from Qwen3-4B on the Hungarian
  production corpus rather than ahead of it.
- **Half of question 6 is unscoreable.** The Hungarian lexicon glosses and the
  Hungarian test queries were authored from one term list, so the query appears
  verbatim in an expected gloss for all 50 Hungarian tests (39 whole-string, 11
  comma-term). The English-glosses-only half is clean and reported; the spec's
  English-versus-English+Hungarian comparison needs Hungarian queries written
  independently of the gloss table.
- **No round-2 worked examples file**; the spec asks for 10.
- **100 questions is a small sample** — the narrow/broad splits are 25 questions
  each, and several comparisons that look decisive in the point estimate are not
  significant.
- **Four of the eight gloss-index variants are contaminated** on the Hungarian
  side; `e9_meaning.csv` carries a `leaked HU tests` audit so the figures cannot
  be read innocently.
- **Thematic retrieval does not work**, and that is a capability gap rather than
  a tuning gap.
- **Qwen3-Embedding-8B has no hosted query path**; its rows are an accuracy
  ceiling, not a deployable configuration.
