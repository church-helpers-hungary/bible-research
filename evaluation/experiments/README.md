# Bible Vector Search Evaluation — Round 2

Comprehensive evaluation of multilingual and original-language vector search, chunking levels (verse, window, pericope, fusions), and original-language concordance search for the Bible.

## Repository Layout

```
evaluation/experiments/
  data/
    build_chunks.py             # Preprocessing, versification mapping, and chunk generation
    build_questions.py          # E7, E8, and E9 question set generators
    build_queries_bundle.py     # Bundles query sets and local runtime check vectors
    processed/                  # Cleaned JSON texts and SQLite concordance
  infra/
    main.tf                     # OpenTofu UpCloud GPU server definition
    cloud-init.yaml             # Automated GPU setup and embedding launch
    run.sh                      # One-click execution with automatic teardown
  src/
    embed.py                    # Multi-model GPU embedding pipeline (M1-M6, M7 conditional)
    eval_e5.py                  # Revised Károli 2011 vs Károli 1908 baseline
    eval_e6.py                  # Chunking level ablation
    eval_e7.py                  # Real user questions benchmark with bootstrap intervals
    eval_e8.py                  # Original language cross-references & thematic parallels
    eval_e9.py                  # Concordance & Meaning -> Strong's evaluation
    word_search.py              # CLI and API for Greek/Hebrew concordance
    combine_report.py           # Report and examples generator
  questions/
    questions.csv               # 100 user questions (50 HU, 50 EN; narrow & broad)
    thematic_parallels.csv      # 30 zero-Strong's thematic parallel test pairs
    word_tests.csv              # 20 concordance checks + 100 meaning queries
  vectors/
    manifest.sha256             # SHA-256 checksums of all vector files
    bge-m3/                     # Dense indices per text & level (L2-norm float16)
    multilingual-e5-large/
    sphilberta/
    berel-3.0/
    qwen3-embedding-0.6b/
    qwen3-embedding-4b/
    qwen3-embedding-8b/
    tfidf-strongs/              # Non-neural Strong's TF-IDF indices
  results/
    report.md                   # Final comprehensive report answering the 6 questions
    examples.md                 # 10 worked examples comparing levels and fused results
    e5.csv ... e9.csv           # Detailed numeric evaluation results
```

## Step-by-Step Rerun Instructions

### 1. Local Environment Setup
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Concordance & Data Building
```bash
# Build chunks and Strong's TF-IDF indices:
python data/build_chunks.py

# Build SQLite concordance & run E9 concordance checks:
python src/eval_e9.py --concordance-only

# Build queries bundle for GPU:
python data/build_queries_bundle.py
```

### 3. UpCloud GPU Embedding Run (Automatic Teardown)
Ensure UpCloud credentials are set in `~/.upcloud.env`:
```bash
export UPCLOUD_USERNAME="..."
export UPCLOUD_PASSWORD="..."
./infra/run.sh
```
The script will:
1. Provision an `NVIDIA L40S` instance in `fi-hel2`.
2. Upload chunk files and `embed.py`.
3. Run `embed.py` in `fp16` across M1, M4, M2, M3, M5, M6, and conditional M7.
4. Download the generated `vectors/` index bundle.
5. Verify `sha256sum -c vectors/manifest.sha256`.
6. **Automatically destroy the GPU server immediately upon completion.**

### 4. Running Local Evaluations & Report Generation
```bash
python src/eval_e5.py
python src/eval_e7.py
python src/eval_e8.py
python src/eval_e9.py
python evaluation/reports/combine_report.py
```
