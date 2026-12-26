#!/usr/bin/env python3
"""
Round 3 GPU Embedding Generation Pipeline.
Runs on UpCloud L40S GPU server (or local GPU/CPU).

Computes:
1. E10 Prefixed Chunks:
   - bge-m3 (M1) on revised-karoli-2011: verse-refprefix, verse-bookprefix
   - bge-m3 (M1) on bsb: verse-refprefix, verse-bookprefix
   Saves vectors.npy (fp16), chunks.parquet (text_sha256, no text), meta.json.
2. E12 Sparse Lexical Weights:
   - BGEM3FlagModel sparse weights on revised-karoli-2011 verse level
   - BGEM3FlagModel sparse weights on bsb verse level
   - Sparse weights on the 198 reviewed questions
   Saves matrix.npz, vocab.json, meta.json in vectors/M1-sparse/<text>/verse/.
3. Reviewed Question Embeddings (198 questions):
   - M1: BAAI/bge-m3 (1024d)
   - M4: intfloat/multilingual-e5-large (1024d, "query: " prefix)
   - M5: Qwen/Qwen3-Embedding-0.6B (1024d, Instruct prefix)
   - M6: Qwen/Qwen3-Embedding-4B (2560d, Instruct prefix)
   - M7: Qwen/Qwen3-Embedding-8B (4096d, Instruct prefix)
   Saves e7_reviewed_questions.npy in each model's queries/ folder.
4. Generates manifest.sha256 and writes DONE.
"""

import argparse
import datetime
import gc
import hashlib
import json
import os
import platform
import time
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import scipy.sparse as sp
import torch
from sentence_transformers import SentenceTransformer


def l2_normalize(vecs: np.ndarray) -> np.ndarray:
    norm = np.linalg.norm(vecs, axis=1, keepdims=True)
    norm = np.maximum(norm, 1e-12)
    return vecs / norm


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compute_manifest(out_dir: Path) -> Path:
    manifest_lines = []
    for p in sorted(out_dir.rglob("*")):
        if p.is_file() and p.name not in ("manifest.sha256", "DONE", "FAILED", "embed_run.log"):
            h = hashlib.sha256()
            with open(p, "rb") as f:
                while chunk := f.read(1024 * 1024):
                    h.update(chunk)
            rel = p.relative_to(out_dir)
            manifest_lines.append(f"{h.hexdigest()}  {rel}\n")
    man_path = out_dir / "manifest.sha256"
    with open(man_path, "w", encoding="utf-8") as f:
        f.writelines(manifest_lines)
    return man_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--in-dir", type=str, default="/data/in")
    parser.add_argument("--out-dir", type=str, default="/data/out")
    args = parser.parse_args()

    in_dir = Path(args.in_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    device = "cuda" if torch.cuda.is_available() else ("mps" if torch.backends.mps.is_available() else "cpu")
    print(f"[$(date -Is)] embed.py starting. Device: {device}, PyTorch: {torch.__version__}", flush=True)

    gpu_stats = {
        "device": device,
        "gpu_name": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu",
        "start_time": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }

    # -------------------------------------------------------------
    # 1. E10: Embed Prefixed Chunks with BAAI/bge-m3 (M1)
    # -------------------------------------------------------------
    print("\n=== STEP 1: E10 Prefixed Chunks (bge-m3) ===", flush=True)
    t0_m1 = time.perf_counter()
    m1_model = SentenceTransformer("BAAI/bge-m3", device=device)
    print(f"Loaded BAAI/bge-m3 in {time.perf_counter() - t0_m1:.2f}s", flush=True)

    prefix_files = [
        ("revised-karoli-2011", in_dir / "revised-karoli-2011__xlmr__prefixes.json", "hu"),
        ("bsb", in_dir / "bsb__xlmr__prefixes.json", "en"),
    ]

    for text_name, p_file, lang in prefix_files:
        if not p_file.exists():
            print(f"WARNING: Prefix file {p_file} not found, skipping {text_name} prefixes.", flush=True)
            continue
        print(f"Loading {p_file.name}...", flush=True)
        with open(p_file, encoding="utf-8") as f:
            p_data = json.load(f)

        for level in ["verse-refprefix", "verse-bookprefix"]:
            chunks = p_data[level]
            print(f"Embedding {text_name} {level}: {len(chunks)} chunks...", flush=True)
            texts = [c["text"] for c in chunks]

            t0 = time.perf_counter()
            vecs = m1_model.encode(
                texts,
                batch_size=256,
                show_progress_bar=True,
                normalize_embeddings=True,
                convert_to_numpy=True,
            )
            vecs = l2_normalize(vecs).astype(np.float16)
            elapsed = time.perf_counter() - t0

            # Output directory
            target_dir = out_dir / "bge-m3" / text_name / level
            target_dir.mkdir(parents=True, exist_ok=True)

            # Save vectors.npy
            np.save(target_dir / "vectors.npy", vecs)

            # Save chunks.parquet with text_sha256 (STRICT LICENSE GUARD: NO TEXT)
            rows = []
            for r_idx, c in enumerate(chunks):
                rows.append({
                    "row": r_idx,
                    "chunk_id": c["chunk_id"],
                    "level": level,
                    "verse_ids": c["verse_ids"],
                    "heading": None,
                    "is_split_part": False,
                    "token_count": c["token_count"],
                    "text_sha256": sha256_text(c["text"]),
                    "translation": text_name,
                    "lang": lang,
                })

            schema = pa.schema([
                ("row", pa.int64()),
                ("chunk_id", pa.string()),
                ("level", pa.string()),
                ("verse_ids", pa.list_(pa.string())),
                ("heading", pa.null()),
                ("is_split_part", pa.bool_()),
                ("token_count", pa.int64()),
                ("text_sha256", pa.string()),
                ("translation", pa.string()),
                ("lang", pa.string()),
            ])
            table = pa.Table.from_pylist(rows, schema=schema)
            assert "text" not in table.column_names, "CRITICAL ERROR: text leaked in chunks.parquet!"
            pq.write_table(table, target_dir / "chunks.parquet", compression="snappy")

            # Save meta.json
            meta = {
                "model_code": "M1",
                "model": "BAAI/bge-m3",
                "model_slug": "bge-m3",
                "text": text_name,
                "level": level,
                "dim": 1024,
                "dtype": "float16",
                "count": len(chunks),
                "elapsed_sec": round(elapsed, 3),
                "chunks_per_sec": round(len(chunks) / elapsed, 1),
                "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            }
            with open(target_dir / "meta.json", "w", encoding="utf-8") as f:
                json.dump(meta, f, indent=2)

            print(f"Saved {text_name} {level} in {elapsed:.2f}s ({len(chunks) / elapsed:.1f} chunks/sec).", flush=True)

    # -------------------------------------------------------------
    # 2. Reviewed Questions Dense Embeddings: M1
    # -------------------------------------------------------------
    q_file = in_dir / "queries_reviewed_bundle.json"
    if q_file.exists():
        with open(q_file, encoding="utf-8") as f:
            q_bundle = json.load(f)
        questions = q_bundle["questions_reviewed"]
        q_texts = [q["question"] for q in questions]
        print(f"\nEmbedding 198 reviewed questions for M1 (bge-m3)...", flush=True)
        q_vecs = m1_model.encode(
            q_texts,
            batch_size=64,
            show_progress_bar=False,
            normalize_embeddings=True,
            convert_to_numpy=True,
        )
        q_vecs = l2_normalize(q_vecs).astype(np.float16)
        m1_q_dir = out_dir / "bge-m3" / "queries"
        m1_q_dir.mkdir(parents=True, exist_ok=True)
        np.save(m1_q_dir / "e7_reviewed_questions.npy", q_vecs)
        print(f"Saved M1 reviewed questions vectors: {q_vecs.shape}", flush=True)
    else:
        print("WARNING: queries_reviewed_bundle.json not found!", flush=True)

    del m1_model
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    # -------------------------------------------------------------
    # 3. E12: Sparse Lexical Weights (BGEM3FlagModel)
    # -------------------------------------------------------------
    print("\n=== STEP 2: E12 Sparse Weights (BGEM3FlagModel) ===", flush=True)
    from FlagEmbedding import BGEM3FlagModel
    t0_flag = time.perf_counter()
    flag_model = BGEM3FlagModel("BAAI/bge-m3", use_fp16=(device == "cuda"), device=device)
    print(f"Loaded BGEM3FlagModel in {time.perf_counter() - t0_flag:.2f}s", flush=True)

    sparse_targets = [
        ("revised-karoli-2011", in_dir / "revised-karoli-2011__xlmr.json"),
        ("bsb", in_dir / "bsb__xlmr.json"),
    ]

    for text_name, f_json in sparse_targets:
        if not f_json.exists():
            print(f"WARNING: {f_json} not found, skipping sparse encoding for {text_name}.", flush=True)
            continue
        with open(f_json, encoding="utf-8") as f:
            data = json.load(f)
        verses = data["verse"]
        texts = [v["text"] for v in verses]
        print(f"Computing sparse lexical weights for {text_name} verse ({len(texts)} verses)...", flush=True)

        t0 = time.perf_counter()
        enc = flag_model.encode(
            texts,
            batch_size=256 if device == "cuda" else 64,
            return_dense=False,
            return_sparse=True,
            return_colbert_vecs=False,
        )
        elapsed = time.perf_counter() - t0
        lex_weights = enc["lexical_weights"]

        # Build vocabulary map: token_id -> column_index
        all_tokens = set()
        for doc_weights in lex_weights:
            all_tokens.update(doc_weights.keys())
        token_to_id = {tok: idx for idx, tok in enumerate(sorted(all_tokens, key=lambda x: int(x) if x.isdigit() else x))}

        # Build CSR matrix
        row_ind = []
        col_ind = []
        data_vals = []
        for doc_idx, doc_weights in enumerate(lex_weights):
            for tok, weight in doc_weights.items():
                row_ind.append(doc_idx)
                col_ind.append(token_to_id[tok])
                data_vals.append(float(weight))

        csr = sp.csr_matrix(
            (data_vals, (row_ind, col_ind)),
            shape=(len(texts), len(token_to_id)),
            dtype=np.float32,
        )

        sparse_dir = out_dir / "M1-sparse" / text_name / "verse"
        sparse_dir.mkdir(parents=True, exist_ok=True)
        sp.save_npz(sparse_dir / "matrix.npz", csr)
        with open(sparse_dir / "vocab.json", "w", encoding="utf-8") as f:
            json.dump(token_to_id, f)

        meta = {
            "model": "BAAI/bge-m3",
            "type": "sparse_lexical_weights",
            "text": text_name,
            "level": "verse",
            "n_docs": len(texts),
            "vocab_size": len(token_to_id),
            "nnz": csr.nnz,
            "elapsed_sec": round(elapsed, 3),
            "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        with open(sparse_dir / "meta.json", "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2)

        print(f"Saved {text_name} sparse matrix: shape={csr.shape}, nnz={csr.nnz} in {elapsed:.2f}s.", flush=True)

    # Encode sparse weights for the 198 reviewed questions
    if q_file.exists():
        print(f"Encoding sparse weights for 198 reviewed questions...", flush=True)
        q_enc = flag_model.encode(
            q_texts,
            batch_size=64,
            return_dense=False,
            return_sparse=True,
            return_colbert_vecs=False,
        )
        q_sparse_dir = out_dir / "M1-sparse" / "queries"
        q_sparse_dir.mkdir(parents=True, exist_ok=True)
        clean_weights = [{str(k): float(v) for k, v in doc.items()} for doc in q_enc["lexical_weights"]]
        with open(q_sparse_dir / "questions_reviewed_sparse.json", "w", encoding="utf-8") as f:
            json.dump(clean_weights, f)
        print(f"Saved questions_reviewed_sparse.json.", flush=True)

    del flag_model
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    # -------------------------------------------------------------
    # 4. Reviewed Questions: M4, M5, M6, M7
    # -------------------------------------------------------------
    if q_file.exists():
        other_models = [
            ("M4", "multilingual-e5-large", "intfloat/multilingual-e5-large", 1024, "query: "),
            ("M5", "qwen3-embedding-0.6b", "Qwen/Qwen3-Embedding-0.6B", 1024, "Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery:"),
            ("M6", "qwen3-embedding-4b", "Qwen/Qwen3-Embedding-4B", 2560, "Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery:"),
            ("M7", "qwen3-embedding-8b", "Qwen/Qwen3-Embedding-8B", 4096, "Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery:"),
        ]

        for m_code, m_slug, hf_id, dim, q_pref in other_models:
            print(f"\n=== Embedding 198 reviewed questions for {m_code}: {m_slug} ===", flush=True)
            t0 = time.perf_counter()
            try:
                mod = SentenceTransformer(hf_id, device=device)
            except Exception as e:
                print(f"ERROR loading {hf_id}: {e}", flush=True)
                continue

            inputs = [f"{q_pref}{t}" if q_pref else t for t in q_texts]
            bsize = 32 if dim >= 2560 else 64
            vecs = mod.encode(
                inputs,
                batch_size=bsize,
                show_progress_bar=False,
                normalize_embeddings=True,
                convert_to_numpy=True,
            )
            vecs = l2_normalize(vecs).astype(np.float16)
            q_dir = out_dir / m_slug / "queries"
            q_dir.mkdir(parents=True, exist_ok=True)
            np.save(q_dir / "e7_reviewed_questions.npy", vecs)
            elapsed = time.perf_counter() - t0
            print(f"Saved {m_code} ({m_slug}) reviewed questions: shape={vecs.shape} in {elapsed:.2f}s.", flush=True)

            del mod
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

    # -------------------------------------------------------------
    # 5. Manifest & Completion
    # -------------------------------------------------------------
    print("\n=== Generating manifest.sha256 ===", flush=True)
    man = compute_manifest(out_dir)
    print(f"Manifest generated at {man}.", flush=True)

    gpu_stats["end_time"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    with open(out_dir / "gpu_stats.json", "w", encoding="utf-8") as f:
        json.dump(gpu_stats, f, indent=2)

    done_file = out_dir / "DONE"
    done_file.touch()
    print(f"[$(date -Is)] All embeddings completed successfully! {done_file} touched.", flush=True)


if __name__ == "__main__":
    main()
