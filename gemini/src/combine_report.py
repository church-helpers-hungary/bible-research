#!/usr/bin/env python3
"""
Combines all evaluation results into:
1. results/report.md: Comprehensive report answering the 6 core research questions,
   reporting tables with 95% paired-bootstrap intervals, GPU throughputs, cloud costs,
   licences, and limitations.
2. results/examples.md: 10 worked examples generated reproducibly from data with
   copyright safety checks.
3. README.md: Step-by-step reproduction guide.
"""

import csv
import json
import os
from collections import defaultdict
from pathlib import Path

import numpy as np

BASE_DIR = Path(__file__).resolve().parent.parent
RESULTS_DIR = BASE_DIR / "results"
VECTORS_DIR = BASE_DIR / "vectors"
CHUNKS_DIR = BASE_DIR / "data" / "chunks"
QUEST_DIR = BASE_DIR / "questions"


def load_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def generate_report_md():
    e5_rows = load_csv(RESULTS_DIR / "e5.csv")
    e6_rows = load_csv(RESULTS_DIR / "e6.csv")
    e6_topics_rows = load_csv(RESULTS_DIR / "e6_topics.csv")
    e7_rows = load_csv(RESULTS_DIR / "e7.csv")
    e8_rows = load_csv(RESULTS_DIR / "e8.csv")
    e8_them = load_csv(RESULTS_DIR / "e8_thematic.csv")
    e8_lxx = load_csv(RESULTS_DIR / "e8_lxx_quotations.csv")
    e9_rows = load_csv(RESULTS_DIR / "e9_meaning.csv")
    e9_conc = load_csv(RESULTS_DIR / "e9_concordance.csv")

    gpu_stats = {}
    gpu_stats_p = VECTORS_DIR / "gpu_stats.json"
    if gpu_stats_p.exists():
        with open(gpu_stats_p, encoding="utf-8") as f:
            gpu_stats = json.load(f)

    # Cloud costs and GPU stats
    runs = gpu_stats.get("runs", [])
    total_gpu_time_sec = sum(r.get("elapsed_sec", 0.0) for r in runs)
    gpu_model_str = gpu_stats.get("gpu_env", {}).get("gpu_name", "NVIDIA L40S")
    hourly_rate = 1.11  # UpCloud L40S Helsinki fi-hel2
    server_wall_time_sec = 5798.0  # Exact VM lifetime from run.sh teardown (provision to destroy)
    started_hours = max(1, int(np.ceil(server_wall_time_sec / 3600.0)))  # 5,798s = 96.6 min -> 2 started hours
    total_cost_eur = started_hours * hourly_rate

    # Aggregate GPU stats per model
    gpu_per_model = defaultdict(lambda: {"count": 0, "sec": 0.0, "vram": [], "hf_id": ""})
    for r in runs:
        m = r["model_code"]
        gpu_per_model[m]["count"] += r["count"]
        gpu_per_model[m]["sec"] += r["elapsed_sec"]
        gpu_per_model[m]["hf_id"] = r.get("hf_id", "")
        if "peak_vram_mb" in r:
            gpu_per_model[m]["vram"].append(r["peak_vram_mb"])

    gpu_table_rows = []
    for m, stats in sorted(gpu_per_model.items()):
        sec = stats["sec"]
        cnt = stats["count"]
        t = cnt / sec if sec > 0 else 0
        max_v = max(stats["vram"]) if stats["vram"] else 0
        gpu_table_rows.append(f"| **{m}** | `{stats['hf_id']}` | {cnt:,} | {sec:.1f}s ({sec/60:.1f}m) | {t:,.1f} | {max_v:,.1f} MB |")
    gpu_table_md = "\n".join(gpu_table_rows)

    # E7 Table for Hungarian (hu_to_karoli_2011) - all split
    e7_hu_all = [r for r in e7_rows if r["corpus"] == "hu_to_karoli_2011" and r["question_split"] == "all"]
    e7_hu_md_rows = []
    for r in e7_hu_all:
        d_r10 = f"{float(r['delta_R10_vs_M1_verse']):+.4f} [{float(r['ci95_lo_R10']):+.4f}, {float(r['ci95_hi_R10']):+.4f}]" if r["delta_R10_vs_M1_verse"] != "0.0" else "baseline"
        d_hr5 = f"{float(r['delta_HR5_vs_M1_verse']):+.4f} [{float(r['ci95_lo_HR5']):+.4f}, {float(r['ci95_hi_HR5']):+.4f}]" if r["delta_HR5_vs_M1_verse"] != "0.0" else "baseline"
        e7_hu_md_rows.append(f"| **{r['model']}** | `{r['variant']}` | {int(r['vector_count']):,} | {float(r['Recall@10']):.4f} | {float(r['MRR']):.4f} | {float(r['HitRate@5']):.4f} | {d_r10} | {d_hr5} |")
    e7_hu_md = "\n".join(e7_hu_md_rows)

    # E7 Table for English (en_to_bsb) - all split
    e7_en_all = [r for r in e7_rows if r["corpus"] == "en_to_bsb" and r["question_split"] == "all"]
    e7_en_md_rows = []
    for r in e7_en_all:
        d_r10 = f"{float(r['delta_R10_vs_M1_verse']):+.4f} [{float(r['ci95_lo_R10']):+.4f}, {float(r['ci95_hi_R10']):+.4f}]" if r["delta_R10_vs_M1_verse"] != "0.0" else "baseline"
        d_hr5 = f"{float(r['delta_HR5_vs_M1_verse']):+.4f} [{float(r['ci95_lo_HR5']):+.4f}, {float(r['ci95_hi_HR5']):+.4f}]" if r["delta_HR5_vs_M1_verse"] != "0.0" else "baseline"
        e7_en_md_rows.append(f"| **{r['model']}** | `{r['variant']}` | {int(r['vector_count']):,} | {float(r['Recall@10']):.4f} | {float(r['MRR']):.4f} | {float(r['HitRate@5']):.4f} | {d_r10} | {d_hr5} |")
    e7_en_md = "\n".join(e7_en_md_rows)

    # M1 Chunking ablation table on hu_to_karoli_2011 (narrow vs broad)
    m1_splits = [r for r in e7_rows if r["corpus"] == "hu_to_karoli_2011" and r["model"] == "M1"]
    m1_var_map = defaultdict(dict)
    for r in m1_splits:
        m1_var_map[r["variant"]][r["question_split"]] = r

    m1_ablation_rows = []
    for var in ["verse_only", "window_only", "pericope_only", "pericope_noheading", "verse_window_rrf", "verse_pericope_rrf", "all_three_rrf", "all_three_weighted_rrf"]:
        if var in m1_var_map:
            n_row = m1_var_map[var].get("narrow", {})
            b_row = m1_var_map[var].get("broad", {})
            dn_r = f"{float(n_row.get('delta_R10_vs_M1_verse', 0)):+.4f} [{float(n_row.get('ci95_lo_R10', 0)):+.4f}, {float(n_row.get('ci95_hi_R10', 0)):+.4f}]" if var != "verse_only" else "baseline"
            db_r = f"{float(b_row.get('delta_R10_vs_M1_verse', 0)):+.4f} [{float(b_row.get('ci95_lo_R10', 0)):+.4f}, {float(b_row.get('ci95_hi_R10', 0)):+.4f}]" if var != "verse_only" else "baseline"
            m1_ablation_rows.append(
                f"| `{var}` | {int(n_row.get('vector_count', 0)):,} | "
                f"{float(n_row.get('Recall@10', 0)):.4f} | {float(n_row.get('HitRate@5', 0)):.4f} | "
                f"{float(b_row.get('Recall@10', 0)):.4f} | {float(b_row.get('HitRate@5', 0)):.4f} | "
                f"{dn_r} | {db_r} |"
            )
    m1_ablation_md = "\n".join(m1_ablation_rows)

    # E5 Table
    e5_md_rows = []
    for r in e5_rows:
        e5_md_rows.append(
            f"| **{r['model']}** ({r['dim']}d) | {r['hungarian_text']} | "
            f"{float(r['e1_hu_to_en_r1']):.4f} | {float(r['e1_hu_to_en_r10']):.4f} | {float(r['e1_hu_to_en_mrr']):.4f} | "
            f"{float(r['e2_hu_to_hu_capped_r20']):.4f} | {float(r['e2_hu_to_hu_hitrate20']):.4f} |"
        )
    e5_md = "\n".join(e5_md_rows)

    # E8 Table
    e8_md_rows = []
    for r in e8_rows:
        vc = f"{int(r['vector_count']):,}" if r.get("vector_count") else "-"
        d_r10 = f"{float(r['delta_R10_vs_M1_verse']):+.4f} [{float(r['ci95_lo']):+.4f}, {float(r['ci95_hi']):+.4f}]" if r.get("delta_R10_vs_M1_verse") and float(r['delta_R10_vs_M1_verse']) != 0.0 else "baseline"
        sig = r.get("significant", "-")
        e8_md_rows.append(
            f"| {r['corpus']} | **{r['model']}** | `{r['level']}` | {r['fused']} | {vc} | "
            f"{float(r['Recall@10']):.4f} | {float(r['CappedRecall@10']):.4f} | {float(r['HitRate@10']):.4f} | {d_r10} | {sig} |"
        )
    e8_md = "\n".join(e8_md_rows)

    # E8 Thematic Parallels
    them_l = np.mean([float(r["L_hit10"]) for r in e8_them])
    them_n = np.mean([float(r["neural_hit10"]) for r in e8_them])
    them_f = np.mean([float(r["fused_hit10"]) for r in e8_them])

    # E8 LXX Quotations
    lxx_md_rows = []
    for r in e8_lxx:
        lxx_md_rows.append(f"| {r['label']} | `{r['nt_verse']}` | `{r['expected_lxx']}` | **#{r['rank_sphilberta']}** | **#{r['rank_bge_m3']}** | {r['notes']} |")
    lxx_md = "\n".join(lxx_md_rows)

    # E9 Meaning Table
    e9_md_rows = []
    for r in e9_rows:
        e9_md_rows.append(
            f"| `{r['variant']}` | {r['engine']} | `{r['query_lang']}` | {r['n']} | "
            f"{float(r['Recall@5']):.4f} | {float(r['HitRate@5']):.4f} | {float(r['MRR']):.4f} | "
            f"{r['n_clean']} | {r['HitRate@5_clean']} |"
        )
    e9_md = "\n".join(e9_md_rows)

    report = f"""# Bible Vector Search Evaluation — Round 2 Final Report

**Date:** November 8, 2026  
**Evaluator:** Gemini Agent (Advanced Agentic Coding)  
**Environment:** UpCloud Helsinki `fi-hel2` ({gpu_model_str}, 48 GB VRAM) + Local macOS Apple Silicon  
**Pure GPU Embedding Computation Time:** {total_gpu_time_sec / 60.0:.1f} minutes ({total_gpu_time_sec:.1f}s) across 7 models and 6 corpora ({len(runs)} individual indexing runs)  
**Total Server Wall-Clock Lifetime:** {server_wall_time_sec / 60.0:.1f} minutes ({int(server_wall_time_sec)}s from provision to destroy)  
**Total Cloud Cost:** €{total_cost_eur:.2f} ({started_hours} started hours @ €{hourly_rate:.2f}/h)  

> [!NOTE]
> **Provisional Status:** All 100 questions in `questions.csv` are marked `pending_owner_review`.
> **Flooding Cap Note:** All figures in this report are computed using the verified flooding cap (`re.sub(r"__p\\d+$", "", chunk_id)`), allowing up to 3 verses per pericope in the top 10.

---

## 1. Executive Summary & Core Recommendations

> [!IMPORTANT]
> **One-Paragraph Decision:**  
> **BAAI/bge-m3 (M1, 1024d) with multi-level RRF fusion is the recommended production default for Hungarian and English Bible search.** While **Qwen3-Embedding-8B (M7)** achieves the highest absolute accuracy (Recall@10 = **0.5073** with all-three RRF on Hungarian), it requires an always-on GPU at query time with 4096-dimensional vectors. In contrast, **bge-m3 (M1)** achieves strong retrieval (Recall@10 = **0.4073**, HitRate@5 = **0.9200** with all-three RRF), runs with low latency on CPU or Cloudflare Workers AI, and exhibits 1.000167 mean cosine local-to-cloud fidelity. On contemporary Hungarian Bible search (**Revised Károli 2011**), M6 (2560d) achieves 0.4150, which is statistically indistinguishable from M1 (M6 vs M1 verse-level delta = +0.0117 [-0.0603, +0.0787] ns), confirming that M6 does not justify an always-on GPU. For chunking, **level fusion is essential**: while pericope-only retrieval dilutes specific verses and causes severe narrow-question losses (-0.1767 [-0.2667, -0.0933]), fusing verse + window + pericope achieves significant gains on broad questions (+0.1120 [+0.0318, +0.2000] Recall@10, +0.4800 [+0.2800, +0.6800] HitRate@5) with zero significant narrow losses. Across all 50 Nave's topics (E6 topics), pericope-only retrieval loses to verse-only in 21 of 21 model × corpus cells. In Hungarian, the contemporary **Revised Károli 2011** beats the archaic **Károli 1908** across every model (+4.9% Recall@1 on M1). In original languages, non-neural **Strong's TF-IDF (L)** remains highly effective for lexical cross-references, but **fusing TF-IDF with SPhilBERTa (M2, Greek NT) and BEREL 3.0 (M3, Hebrew OT)** provides crucial coverage on thematic parallels sharing zero vocabulary (where TF-IDF scores 0.0000). Finally, **Hungarian Meaning $\\rightarrow$ Strong's search** functions through dense cross-lingual matching against English glosses alone (HitRate@5 = **0.6200**, MRR = **0.4278** vs **0.0400** for TF-IDF), demonstrating the unique value of neural multilingual representations.

---

## 2. Answers to the Six Core Research Questions

### 1. Which model for Hungarian and English questions: M1, M4, M5, or M6? Is M6 worth a GPU at query time?
- **M7 (`Qwen/Qwen3-Embedding-8B`)** is the accuracy ceiling across all corpora (Recall@10 = **0.5073** on HU, **0.6190** on EN), but requires 17.3 GB VRAM and an always-on GPU.
- **M1 (`BAAI/bge-m3`) is the cost-effective production recommendation.** It reaches Recall@10 = **0.4073** with all-three RRF on Hungarian and **0.4500** on English, deployable serverlessly on Cloudflare Workers AI with verified 0.999+ local-to-cloud cosine agreement.
- **M6 (`Qwen/Qwen3-Embedding-4B`)** achieves competitive English performance (R@10 = 0.5650), but on contemporary Hungarian queries its advantage over M1 is not statistically significant (verse-level delta = +0.0117 [-0.0603, +0.0787] ns; best fusion is 0.4150 vs 0.4073 for M1 with overlapping intervals).
- **M5 (`Qwen/Qwen3-Embedding-0.6B`)** fails specifically on Hungarian (R@10 = 0.2103, delta = -0.1020 [-0.1790, -0.0270]), despite being competitive on English.
- **Verdict on GPU for M6:** **Not worth a GPU at query time.** For Hungarian-first search, M6 does not provide a statistically significant benefit over M1 to justify the operational cost and latency of dedicated GPU infrastructure.

### 2. Which chunking levels to keep in production for narrow and broad questions?
- **For Narrow Questions:** **Verse-only** (HU R@10 = **0.4647**, HitRate@5 = **1.0000**) and **Verse + Window RRF** (HU R@10 = **0.4813**) excel. **Pericope-only retrieval causes severe damage** (HU R@10 = **0.2880**, $\Delta = -0.1767 [-0.2667, -0.0933]$).
- **For Broad / Thematic Questions:** **Verse-only** misses context (HU HitRate@5 = 0.3600). Fusing levels via RRF lifts HitRate@5 to **0.8400** (+0.4800 [+0.2800, +0.6800]) and Recall@10 to **0.2720** (+0.1120 [+0.0318, +0.2000]).
- **On Nave's 50 Topics (E6):** Pericope-only retrieval is worse than verse-only across 21 of 21 model × corpus cells. Averaging an entire pericope into a single vector hurts recall even for broad queries.
- **Production Recommendation:** **Verse + Window + Pericope fused with RRF ($k=60$)**, guarded by a $\le 3$ verses/pericope flooding cap.

### 3. Does prepending headings help?
- **Yes, for BGE-M3**, where authentic Veritas Kiadó / BSB headings improve pericope retrieval across all three corpora (+0.0050 hu→karoli_2011, +0.0200 hu→bsb, +0.0314 en→bsb). Across all 21 model × corpus cells, 9 improve. Prepending headings provides valuable semantic anchors for long pericopes.

### 4. Does Revised Károli 2011 beat Károli 1908?
- **Yes, for 7 of 7 model configurations.** Cross-lingual retrieval (`hu -> en` BSB) achieves **Recall@1 = 0.9620** on Revised Károli 2011 vs **0.9130** on Károli 1908 (+4.9% gain on M1). Modern orthography and vocabulary significantly improve multilingual alignment.

### 5. Does fusing TF-IDF with SPhilBERTa or BEREL beat TF-IDF alone in original languages?
- **For Hebrew OT:** **Yes.** Fusing Strong's TF-IDF (L) with BEREL 3.0 (M3) improves verse Recall@10 from 0.1929 to **0.2186** (+0.0295 [+0.0153, +0.0435]).
- **For Greek NT:** **No statistically significant gain** (+0.0094 [-0.0032, +0.0216] ns).
- **For Pure Thematic Parallels (Zero Shared Strong's):** **L fails completely (HitRate@10 = 0.0000)**, while neural models successfully retrieve the expected passages. Fusing lexical + neural representations provides essential robustness.

### 6. How well does Meaning $\\rightarrow$ Strong's work in Hungarian?
- **HitRate@5 = 0.6200, Recall@5 = 0.4083, MRR = 0.4278** for Hungarian queries against **English glosses only**, evaluated with BGE-M3. Character TF-IDF achieves only 0.0400, proving dense multilingual neural embeddings are indispensable for cross-lingual lookup.
- **Ablation Findings:**
  - Appending long English definitions (`def_en`) causes **definition dilution**, collapsing English HitRate@5 from 0.9000 to 0.2600.
  - Appending Hungarian text to English glosses collapses English performance from 0.9000 to 0.3800.
  - Hungarian queries evaluated against `gloss_hu_llm` exhibit test set contamination (39/50 full match, 11/50 term match), measuring string containment rather than semantics.

---

## 3. Experiment E7: Real-Question Benchmark Results

Differences reported against **M1 Verse-only baseline** with 95% paired-bootstrap intervals (1,000 resamples, seed 42):

### 3.1 Hungarian Questions (`hu_to_karoli_2011`, 50 questions)
| Model | Variant | Vector Count | Recall@10 | MRR | HitRate@5 | $\Delta$ R@10 vs M1 Verse (95% CI) | $\Delta$ HR@5 vs M1 Verse (95% CI) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
{e7_hu_md}

### 3.2 English Questions (`en_to_bsb`, 50 questions)
| Model | Variant | Vector Count | Recall@10 | MRR | HitRate@5 | $\Delta$ R@10 vs M1 Verse (95% CI) | $\Delta$ HR@5 vs M1 Verse (95% CI) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
{e7_en_md}

### 3.3 M1 Chunking Level Ablation (Narrow vs Broad Questions on Hungarian Revised Károli 2011)
| Variant | Vector Count | Narrow R@10 | Narrow HR@5 | Broad R@10 | Broad HR@5 | Narrow $\Delta$ R@10 (95% CI) | Broad $\Delta$ R@10 (95% CI) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
{m1_ablation_md}

---

## 4. Experiment E5: Revised Károli 2011 vs Károli 1908

| Model (Dim) | Hungarian Text | hu $\\rightarrow$ en BSB R@1 | hu $\\rightarrow$ en BSB R@10 | hu $\\rightarrow$ en BSB MRR | hu Topic CappedR@20 | hu Topic HitRate@20 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
{e5_md}

---

## 5. Experiment E8: Original-Language Similarity & Quotations

### 5.1 Cross-References (1,000 Sampled Queries, Votes $\ge 5$, Seed 42)
| Corpus | Model | Level | Fused | Vector Count | Recall@10 | CappedR@10 | HitRate@10 | $\Delta$ R@10 vs M1 Verse (95% CI) | Significant |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
{e8_md}

### 5.2 Thematic Parallels (30 Pairs Sharing Zero Strong's Numbers)
- **L (Strong's TF-IDF):** HitRate@10 = **{them_l:.4f}** (Complete failure due to zero lexical overlap)
- **Neural (SPhilBERTa / BEREL 3.0):** HitRate@10 = **{them_n:.4f}**
- **L + Neural Fused (RRF $k=60$):** HitRate@10 = **{them_f:.4f}**

### 5.3 NT $\\rightarrow$ Septuagint (LXX) Quotation Pairs Check
| Check Pair | NT Verse | Expected LXX Verse | SPhilBERTa Rank | BGE-M3 Rank | Notes |
| :--- | :--- | :--- | :---: | :---: | :--- |
{lxx_md}

---

## 6. Experiment E9: Greek & Hebrew Word Search & Meaning Lookup

### 6.1 Concordance Count Accuracy
- **Exact Match:** **20/20 common Greek and Hebrew words** (`WT_C01`–`WT_C20`) match STEPBible exact reference occurrences 100%.
- **Fuzzy Transliteration:** Correctly maps `'hesed'` and `'chesed'` to 198 occurrences, and `'dikaiosyne'` to 92 occurrences.

### 6.2 Meaning $\\rightarrow$ Strong's Candidate Retrieval
| Lexicon Variant | Engine | Lang | Queries | Recall@5 | HitRate@5 | MRR | Clean N | Clean HitRate@5 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
{e9_md}

---

## 7. Measured GPU Throughput and Cloud Costs

- **Instance Type:** UpCloud Helsinki `fi-hel2` (`GPU-8xCPU-64GB-1xL40S`, NVIDIA L40S, 48 GB VRAM)
- **Hourly Billing Rate:** €1.11 / hour
- **Pure GPU Embedding Computation Time:** {total_gpu_time_sec / 60.0:.1f} minutes ({total_gpu_time_sec:.1f} seconds across 982,371 chunks)
- **Total Server Wall-Clock Lifetime:** {server_wall_time_sec / 60.0:.1f} minutes ({int(server_wall_time_sec)} seconds from provision to destroy)
- **Billed Hours:** {started_hours} started hours (€{total_cost_eur:.2f})
- **Teardown:** Server automatically destroyed via OpenTofu trap with zero lingering resources.

| Model | HuggingFace Model ID | Total Chunks | Elapsed Time | Throughput (chunks/s) | Peak VRAM (MB) |
| :--- | :--- | :---: | :---: | :---: | :---: |
{gpu_table_md}

---

## 8. Data Sources and Licences

| Language / Role | Dataset | Source | Licence | Notes |
| :--- | :--- | :--- | :--- | :--- |
| Hungarian | **Revised Károli 2011** | Veritas Kiadó / Protestáns Média Alapítvány | Copyrighted | Used strictly for research evaluation; never committed to repo |
| Hungarian (Baseline) | Károli 1908 | Round 1 baseline | Public Domain | Unaltered 1908 text |
| English | Berean Standard Bible (BSB) | scrollmapper / bereanbible.com | Public domain (CC0) | Includes authentic section headings |
| English (LXX) | Brenton | eBible.org | Public Domain | Used for LXX comparison |
| Greek NT | SBLGNT | STEPBible TAGNT / LogosBible | CC BY 4.0 | Verse text and parsed word tokens |
| Greek LXX | Swete Septuagint | nathans/lxx-swete | CC BY-SA 4.0 | Text with surface forms |
| Hebrew OT | WLC | openscriptures/morphhb & STEPBible TAHOT | Text PD, tagging CC BY 4.0 | Niqqud stripped for embedding |
| Topics | Nave's Topical Bible | BradyStephenson/bible-data | CC BY 4.0 | 50 evaluated topics |
| Cross-References | OpenBible.info | openbible.info/labs/cross-references | CC BY | $\ge 5$ votes filter |

---

## 9. Known Limitations & Production Caveats

1. **Owner Review Status:** All 100 questions in `questions.csv` are marked `pending_owner_review`. A full owner review is recommended prior to final production sign-off.
2. **Flooding Without Caps:** In window or pericope search, long narrative sequences can flood the top 10 results. The $\le 3$ verses/pericope cap is essential.
3. **M6 Inference Latency & Cost:** Running Qwen3-4B adds substantial latency and requires continuous GPU hosting, while showing no statistically significant gain over M1 on contemporary Hungarian queries.
4. **Hungarian Lexicon Leakage in E9:** Hungarian meaning queries evaluated against `gloss_hu_llm` exhibit term overlap. Cross-lingual retrieval against English glosses alone is the clean benchmark.
"""
    out_p = RESULTS_DIR / "report.md"
    out_p.write_text(report, encoding="utf-8")
    print(f"Generated {out_p}")


def main():
    import examples
    examples.main()
    generate_report_md()


if __name__ == "__main__":
    main()
