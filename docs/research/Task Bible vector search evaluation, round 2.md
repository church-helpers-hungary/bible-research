# Task: Bible vector search evaluation, round 2

Nov 7, 2026 · @aron

## Goal

**Find out, by measurement, which embedding model and which chunking level (verse, window, pericope, or a fusion of them) best answers real Hungarian and English questions, and add Greek/Hebrew word search.** Like round 1, this is a reproducible experiment with numeric results and a recommendation, not a production system.

The pipeline under test:

1. A user asks in Hungarian or English.
2. A multilingual model finds the best verses in the Revised Károli 2011 or BSB index.
3. The verse IDs give the Greek or Hebrew text.
4. Similar passages are found in the original language.
5. Optionally, the user looks up a single Greek or Hebrew word.

**What round 1 established** (keep these as fixed decisions):

- bge-m3 is the baseline for Hungarian/English text → verse (hu→en Recall@1 0.913 on whole verses).
- For original-language similarity, Strong's-number TF-IDF beats every embedding model; SPhilBERTa (Greek NT) and frozen BEREL (Hebrew) are the best neural options.
- Greek accents must be kept for embeddings: stripping them halves SPhilBERTa's accuracy.
- Fine-tuning BEREL is not worth repeating.
- The real-question step was never measured: round 1 matched whole verses (E1) and topic names (E2) only. Closing that gap is the main purpose of round 2.

## Data

| Language | Text | Source | Licence | Use |
| --- | --- | --- | --- | --- |
| Hungarian | **Revised Károli 2011** (Veritas Kiadó, Protestáns Média Alapítvány) | Provided by the project owner | Copyrighted: experiment only, never commit or publish the text | Replaces Károli 1908 |
| Hungarian (baseline) | Károli 1908 | Round 1 vectors | Public domain | Comparison only, not re-embedded |
| English | Berean Standard Bible (BSB) | scrollmapper/bible\_databases | Public domain (CC0) | As in round 1 |
| English (LXX) | Brenton | eBible.org | Public domain | Greek LXX ↔ English only |
| Greek NT | SBLGNT via STEPBible TAGNT | STEPBible-Data | CC BY 4.0 | Text + word tokens |
| Greek LXX | Swete | nathans/lxx-swete | CC BY-SA 4.0 | Text; surface forms only |
| Hebrew | Westminster Leningrad Codex | openscriptures/morphhb, STEPBible TAHOT | Text public domain, tagging CC BY 4.0 | Text + word tokens |
| Topics | Nave's Topical Bible | BradyStephenson/bible-data | CC BY 4.0 | E2 |
| Cross-references | OpenBible.info | openbible.info/labs/cross-references | CC BY | E3, E8 |

**Section headings** (for pericope boundaries and heading text): take them from the Revised Károli 2011 and BSB sources. If a source has none, borrow BSB's boundaries through the verse ID and report it.

**Versification:** key every verse by OSIS id (`Gen.1.1`), as in round 1. Report how many Revised Károli verses fail to pair with BSB, by book. Apply the Copenhagen Alliance versification mapping if time allows; otherwise exact-key pairing as before.

**Preprocessing:** reuse round 1's scripts. Hebrew for embeddings: strip niqqud and cantillation (U+0591–U+05C7), maqaf → space, remove sof pasuq. Greek for embeddings: NFC, **accents kept**. For word search (E9) store a second, accent-stripped and lower-cased column.

## Chunking

**Every text is embedded at three levels, each stored as its own index.**

&#91;embedded content: three chunking levels · merged back to verses\]

| Level | Rule |
| --- | --- |
| Verse | One chunk per verse. |
| Window | 3 consecutive verses, stride 2 (one verse of overlap). Never crosses a pericope boundary; a pericope's last window may hold 2 verses. |
| Pericope | From one section heading to the next. |
| Long pericope | If the token count (counted with each model's own tokenizer) exceeds 80% of the model's limit, cut at verse boundaries into parts of \~200 tokens with one verse of overlap. Limit is 512 for e5, SPhilBERTa and BEREL; treat bge-m3 and Qwen3 as 512 too, for quality. |

**Hungarian and English (Revised Károli 2011, BSB, Brenton):** prepend the section heading to the pericope text and to every part of a split pericope (`"A világ teremtése. Kezdetben..."`). Also build one pericope index **without** headings for the ablation in E6.

**Greek and Hebrew**, three differences:

- **Boundaries** come from the texts' own paragraph markers: petuhot and setumot (פ / ס) in the WLC, paragraph breaks in the SBLGNT. Swete's LXX has none, so borrow BSB's (or Brenton's) boundaries through the verse ID.
- **No heading** is prepended; the originals have none, and a Hungarian or English title would skew the vector.
- **TF-IDF too:** build the Strong's TF-IDF baseline at all three levels (one bag of lemmas per chunk).

**Per chunk, record:** `chunk_id`, `level`, `verse_ids` (ordered), `text`, `translation`, `lang`, `heading` (or null), `token_count` per model, `is_split_part`.

## Models

| ID | Model | Embeds | Levels | Notes |
| --- | --- | --- | --- | --- |
| M1 | `BAAI/bge-m3` | Revised Károli, BSB, Brenton, Greek NT, LXX, Hebrew | all 3 | Baseline. Dense vectors only. 1024 dims. |
| M4 | `intfloat/multilingual-e5-large` | Revised Károli, BSB | all 3 | ` query:  ` / ` passage:  ` prefixes required. Best Hungarian topic model in round 1. |
| M2 | `bowphs/SPhilBerta` | Greek NT, LXX, BSB, Brenton | all 3 | Accents kept. 768 dims. |
| M3 | `dicta-il/BEREL_3.0`, frozen | Hebrew | all 3 | Mean pooling with the attention mask, as in round 1. No fine-tuning. |
| M5 | `Qwen/Qwen3-Embedding-0.6B` | Revised Károli, BSB | all 3 | New. 1024 dims. Instruction on the query side only, in the model card's format. |
| M6 | `Qwen/Qwen3-Embedding-4B` | Revised Károli, BSB | all 3 | New. 2560 dims; also score it truncated to 1024 and 1536 dims (renormalise after truncation). GPU only. |
| L | Strong's TF-IDF | Greek NT, Hebrew (LXX if lemmas exist) | all 3 | Non-neural baseline, as in round 1. |

- **Normalise** every vector and use cosine similarity, as in round 1. Brute force in numpy or faiss is fine at this size.
- **Record the exact query prefix or instruction** used for each model in its `meta.json`, and use the identical string at query time.
- **Qwen3-Embedding-8B** is run only if M6 beats M1 significantly on E7 (see the decision rule).

## Experiments

### E5: Revised Károli 2011

Rerun round 1's E1 (hu↔en, verse level, same 1,000-verse sample, seed 42) and E2 (50 Nave's topics in Hungarian) with Revised Károli 2011 in place of Károli 1908, for M1, M4, M5 and M6. Put the Károli 1908 round-1 numbers in the same table as the baseline.

### E7: Real-question test set (build this first)

E6 and the model comparison are scored on it.

- **100 questions:** 50 Hungarian, 50 English, written the way users ask ("mit mond a Biblia az aggodalomról?", "how should I forgive someone who hurt me?"). Do not copy verse wording into the questions.
- **Expected answers:** 3–5 verse IDs per question, from Nave's topics or chosen by hand; store who chose them. Mark questions for the project owner's review in `questions.csv` before the final run.
- **Tags:** *narrow* (one verse expected, e.g. "ne aggódj") or *broad* (a theme, e.g. "hogyan legyen békességem"); aim for half each.
- **Corpus:** Hungarian questions against Revised Károli and against BSB; English questions against BSB.

### E6: Which chunking level works

For each model (M1, M4, M5, M6) and text, score these variants on E7 and E2:

| Variant | What it tests |
| --- | --- |
| Verse only | Baseline |
| Window only | Multi-verse thoughts |
| Pericope only | Broad questions |
| Pericope without headings | Whether the heading helps |
| Verse + window (RRF) | Cheapest pair |
| Verse + pericope (RRF) | Pair without windows |
| All three (RRF, k = 60) | The full plan |
| All three, weighted RRF | Whether one level should count more; tune weights on half the questions, report on the other half |

**Scoring rules**

- **Verse ranking:** expand each chunk hit to its verses with the chunk's score, keep the best score per verse, rank verses. Report Recall@10, MRR and nDCG@10.
- **Passage hit:** HitRate@5, a question is answered when any of the top 5 chunks contains an expected verse.
- **Flooding cap:** at most 3 verses from one pericope in the verse top 10.
- **Uncertainty:** report every difference against "verse only, M1" with a 95% paired-bootstrap interval (1,000 resamples, seed 42).
- **Split by tag:** report narrow and broad questions separately as well as together.
- **Cost:** list the vector count of each variant.

**Decision rule:** a level, model or fusion is recommended only if it improves Recall@10 or HitRate@5 significantly (interval excludes zero) for at least one question type without significantly hurting the other. M6 additionally has to beat M1 to justify a GPU or paid API at query time.

### E8: Original-language similarity by level and fused

- **Benchmark:** round 1's E3 (OpenBible cross-references, votes ≥ 5, 1,000 queries, seed 42) for Hebrew, Greek NT and Greek NT+LXX.
- **Extra set:** 30 hand-picked thematic parallels that share no Strong's numbers (e.g. Isaiah 53:5 → 53:4, 53:8), because the cross-reference benchmark favours lexical overlap.
- **Query:** the verse vector against the verse index; the window or pericope containing the verse against its own index; hits mapped back to verses.
- **Variants:** each of L, M2/M3 and M1 at each level; L + M2 (Greek) and L + M3 (Hebrew) fused with RRF at verse level and across all levels.
- **Metrics:** Recall@10, capped Recall@10 and HitRate@10, as in round 1, plus the 5 NT → LXX quotation pairs.

### E9: Greek and Hebrew word search

A concordance, not vector search. Build a `word_tokens` table from STEPBible TAGNT and TAHOT:

```sql
CREATE TABLE word_tokens (
  verse_id   INTEGER NOT NULL,
  position   INTEGER NOT NULL,
  lang       TEXT NOT NULL,      -- 'grc' | 'hbo' | 'arc'
  surface    TEXT NOT NULL,      -- as printed
  surface_n  TEXT NOT NULL,      -- accents / niqqud stripped, lower case
  lemma      TEXT,
  lemma_n    TEXT,
  translit   TEXT,
  strong     TEXT,               -- 'G26', 'H2617'
  morph      TEXT,
  gloss_en   TEXT,
  PRIMARY KEY (verse_id, lang, position)
);
```

- **Lookups to support:** Strong's number; lemma with or without accents or vowel points; transliteration (fuzzy: agape, hesed, chesed); inflected surface form (FTS5 on `surface_n`); Hungarian or English meaning.
- **Meaning → Strong's:** embed the lexicon glosses with M1 and match the query against them, returning ranked Strong's candidates. Compare two variants: English glosses only, and English glosses plus LLM-translated Hungarian glosses (marked machine-generated).
- **Septuagint:** surface-form search only, unless an LXX lemma source with a compatible licence is found.
- **Checks:** concordance counts for 20 common words must equal STEPBible's counts; meaning → Strong's scored by Recall@5 on 50 Hungarian and 50 English words with expected Strong's numbers.
- **Output:** a small CLI or function returning keyword-in-context rows (the word highlighted, plus the Revised Károli and BSB renderings of the verse) and counts per book.

## Running the embedding on UpCloud

**Embedding runs on a temporary UpCloud GPU server; the vectors are downloaded and everything else (evaluation, search) runs locally.** Expected: \~60M tokens, \~35 minutes of GPU time, 1–2 started hours at €1.11/h (NVIDIA L40S, Helsinki `fi-hel2`).

| Model | Tokens (estimate) | L40S time (estimate) |
| --- | --- | --- |
| M1 bge-m3 | 18.8M | \~8 min |
| M4 multilingual-e5-large | 8.9M | \~4 min |
| M2 SPhilBERTa | 11.5M | \~1 min |
| M3 BEREL | 2.3M | <1 min |
| M5 Qwen3-Embedding-0.6B | \~9M | \~3 min |
| M6 Qwen3-Embedding-4B | \~9M | \~15–20 min |

The GPU throughputs are assumptions; measure and report the real ones.

```hcl
terraform {
  required_providers {
    upcloud = { source = "UpCloudLtd/upcloud" }
  }
}

resource "upcloud_server" "embed" {
  hostname = "bible-embed"
  zone     = "fi-hel2"
  plan     = "GPU-8xCPU-64GB-1xL40S"   # confirm with: upctl server plans

  template {
    storage = "<GPU-ready Ubuntu template UUID>"  # else install the NVIDIA driver in cloud-init
    size    = 150
  }

  network_interface { type = "public" }
  login { keys = [file("~/.ssh/id_ed25519.pub")] }
  user_data = file("cloud-init.yaml")  # installs deps, waits for /data/in/READY, runs embed.py, touches /data/out/DONE
}

output "ip" { value = upcloud_server.embed.network_interface[0].ip_address }
```

```bash
terraform apply -auto-approve
IP=$(terraform output -raw ip)

rsync -avz ./chunks/ root@$IP:/data/in/ && ssh root@$IP touch /data/in/READY
until ssh root@$IP test -f /data/out/DONE; do sleep 60; done

rsync -avz --partial root@$IP:/data/out/ ./vectors/
(cd vectors && sha256sum -c manifest.sha256)

terraform destroy -auto-approve   # only after the checksum passes
```

- **Upload chunks, not models:** send the chunk files (built locally from the Chunking rules); let the server download model weights from Hugging Face and pin each model to a revision hash.
- **Copyrighted text:** the Revised Károli chunks exist on the server only for the run and are deleted with it. Never put them in object storage, logs or the repository.
- **Precision:** fp16 on the GPU; store vectors as float16.
- **Log per model:** chunks per second, peak GPU memory, wall time, and the run's total cost.
- **Fallback:** if UpCloud is unavailable, M1–M5 can run locally on the M1 (\~6–8 h); M6 cannot.
- **Query-time consistency:** if live questions will later be embedded by a hosted bge-m3 (e.g. Cloudflare Workers AI), embed 100 verses both ways and report the cosine between the two runtimes; require ≥ 0.99 before mixing them.

## Output format

**One separate index per model × text × level** (about 60, \~1.7 GB as float16). Never put two models, texts or levels in the same file.

```
vectors/
  manifest.sha256
  bge-m3/
    revised-karoli-2011/
      verse/      vectors.npy  chunks.parquet  meta.json
      window/     ...
      pericope/   ...
      pericope-noheading/  ...
    bsb/ ...
    sblgnt/ ...
    lxx-swete/ ...
    wlc/ ...
  qwen3-embedding-4b/ ...
  tfidf-strongs/
    wlc/verse/    matrix.npz  vocab.json  chunks.parquet  meta.json
```

| File | Contents |
| --- | --- |
| `vectors.npy` | float16, shape (chunks, dims), L2-normalised, row i = chunk i |
| `chunks.parquet` | `row`, `chunk_id`, `level`, `verse_ids`, `heading`, `is_split_part`, `token_count`, `text_sha256` (a hash, not the text) |
| `meta.json` | model id and Hugging Face revision hash, dims, dtype, normalisation, query prefix or instruction, max sequence length, chunking parameters, text source and licence, created at, run host |
| `manifest.sha256` | Checksums of every file |

The same separation carries into any database built later: one pgvector table or one Vectorize index per model, text and level.

## Fixes, deliverables and done when

**Fix from round 1 first**

- **Report error:** the E4b section of `gemini/results/report.md` lists Deuteronomy, 1 Samuel, Job, Jeremiah and Amos as test books; `claude/results/e4_meta.json` puts them in training. The real test books are 2 Chronicles, Esther, Exodus, Joshua, Micah, Nehemiah, Numbers, Proverbs, Ruth. Correct the text.
- **LXX lemmas:** the round-1 report says 16,422 Strong's lemmas were mapped onto Swete's Septuagint, whose source holds surface forms only. Document where the mapping came from and its licence, or drop LXX from the TF-IDF baseline.
- Keep everything else from round 1: seed 42, cached vectors, reports generated from CSVs.

**Deliverables**

```
data/          download, preprocessing, chunking scripts (no copyrighted text committed)
infra/         main.tf, cloud-init.yaml, run.sh
src/           embed.py, eval_e5.py ... eval_e9.py, word_search.py, combine_report.py
questions/     questions.csv (E7), thematic_parallels.csv (E8), word_tests.csv (E9)
results/       e5.csv ... e9.csv, examples.md, report.md
README.md      step-by-step rerun, local and UpCloud
```

`results/report.md` starts with a one-paragraph recommendation that answers:

1. Which model for Hungarian and English questions: M1, M4, M5 or M6? Is M6's gain worth a GPU at query time?
2. Which levels to keep in production, for narrow and broad questions?
3. Does prepending headings help?
4. Does Revised Károli 2011 beat Károli 1908?
5. Does fusing TF-IDF with SPhilBERTa or BEREL beat TF-IDF alone in the original languages?
6. How well does meaning → Strong's work in Hungarian?

Then: result tables per experiment with bootstrap intervals, 10 worked examples (question, top hits per level, fused result), measured GPU throughput and total cloud cost, data sources with licences, and known limitations.

**Done when**

- `questions.csv` exists and was reviewed by the project owner before the final run.
- Every index in the Output format exists, with `meta.json`, and `manifest.sha256` verifies locally.
- The UpCloud server is destroyed and the run's cost is reported.
- E5–E9 tables are filled, each comparison against M1 verse-only carries a 95% interval, and the report answers the six questions above.
- The project reruns on another machine from the README.
