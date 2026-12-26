#!/usr/bin/env python3
"""bge-m3 dense embeddings for the sermon chunks. Runs on the UpCloud L40S (never on the Mac).

Input : embed_in.jsonl.gz, lines {"i": n, "t": text}
Output: vectors.npy  float16 [N, 1024], unit length, row n = chunk i (same order as chunks.jsonl.gz)
        stats.json, DONE

Same vector as Cloudflare Workers AI @cf/baai/bge-m3 (the query side): CLS token, L2-normalised.
Parallel: 8 DataLoader worker processes tokenise while the GPU runs the previous batch; chunks are
sorted by length so batches have little padding.
"""
import argparse, gzip, json, time
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader, Dataset
from transformers import AutoModel, AutoTokenizer

MODEL, MAX_LEN, BATCH = "BAAI/bge-m3", 768, 128


class Texts(Dataset):
    def __init__(self, order, texts):
        self.order, self.texts = order, texts
    def __len__(self):
        return len(self.order) // BATCH + (len(self.order) % BATCH > 0)
    def __getitem__(self, b):                        # one item = one batch (tokenised in a worker process)
        idx = self.order[b * BATCH:(b + 1) * BATCH]
        enc = TOK([self.texts[i] for i in idx], padding=True, truncation=True, max_length=MAX_LEN, return_tensors="pt")
        return torch.tensor(idx), enc["input_ids"], enc["attention_mask"]


def main():
    global TOK
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    out = Path(a.out_dir); out.mkdir(parents=True, exist_ok=True)

    rows = [json.loads(l) for l in gzip.open(a.inp, "rt")]
    if a.limit:
        rows = rows[:a.limit]
    assert [r["i"] for r in rows] == list(range(len(rows)))
    texts = [r["t"] for r in rows]
    order = sorted(range(len(texts)), key=lambda i: -len(texts[i]))
    print(f"{len(texts):,} chunks", flush=True)

    TOK = AutoTokenizer.from_pretrained(MODEL)
    model = AutoModel.from_pretrained(MODEL, torch_dtype=torch.float16).cuda().eval()
    vecs = np.zeros((len(texts), 1024), dtype=np.float16)
    dl = DataLoader(Texts(order, texts), batch_size=None, shuffle=False, num_workers=8, prefetch_factor=4)
    t0, done, truncated = time.time(), 0, 0
    with torch.inference_mode():
        for idx, ids, mask in dl:
            h = model(input_ids=ids.cuda(non_blocking=True), attention_mask=mask.cuda(non_blocking=True)).last_hidden_state[:, 0]
            h = torch.nn.functional.normalize(h.float(), dim=-1)
            vecs[idx.numpy()] = h.cpu().numpy().astype(np.float16)
            truncated += int((mask.sum(1) >= MAX_LEN).sum())
            done += len(idx)
            if (done // BATCH) % 50 == 0:
                print(f"{done:,}/{len(texts):,}  {done / (time.time() - t0):.0f} chunks/s", flush=True)
    secs = time.time() - t0
    norms = np.linalg.norm(vecs.astype(np.float32), axis=1)
    assert np.isfinite(vecs).all() and abs(norms - 1).max() < 0.01, "bad vectors"
    np.save(out / "vectors.npy", vecs)
    (out / "stats.json").write_text(json.dumps({"n": len(texts), "seconds": round(secs, 1),
                                                "chunks_per_s": round(len(texts) / secs), "truncated": truncated}))
    (out / "DONE").write_text("ok")
    print(f"done in {secs:.0f}s, truncated at {MAX_LEN} tokens: {truncated}", flush=True)


if __name__ == "__main__":
    main()
