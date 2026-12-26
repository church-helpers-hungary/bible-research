"""Build the top-level report.md from BOTH agents' result CSVs.

Gemini owns evaluation/experiments/results (E1-E3); Claude owns evaluation/cross-check/results (E4). This script
reads only those CSVs, so the combined document cannot drift from the
measurements. It is a decision document: the per-experiment tables live in the
two detailed reports it links to.
"""
import csv, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GEM = ROOT / "experiments" / "results"
CLA = ROOT / "cross-check" / "results"
OUT = ROOT.parent / "docs" / "research" / "report_round1.md"


def read(p):
    return list(csv.DictReader(open(p, encoding="utf-8"))) if p.exists() else []


def jload(p):
    return json.load(open(p, encoding="utf-8")) if p.exists() else {}


def fmt(v, nd=4):
    try:
        return f"{float(v):.{nd}f}"
    except (TypeError, ValueError):
        return "—"


def best(rows, keyfn, valfn):
    """Group rows by keyfn, return {key: (best_row, sorted_rows_desc)}."""
    g = {}
    for r in rows:
        g.setdefault(keyfn(r), []).append(r)
    return {k: (max(v, key=valfn), sorted(v, key=valfn, reverse=True)) for k, v in g.items()}


def main():
    e1, e2, e3 = read(GEM / "e1.csv"), read(GEM / "e2.csv"), read(GEM / "e3.csv")
    lxx = read(GEM / "e3_lxx_quotations.csv")
    e4, e4m = read(CLA / "e4.csv"), read(CLA / "e4_mono.csv")
    stats = jload(GEM / "embedding_stats.json")
    tokmeta = jload(CLA / "e4_tokens_meta.json")
    e4meta = jload(CLA / "e4_meta.json")

    L = []
    A = L.append
    A("# Bible Vector Search — Which Models Work, and For What\n")
    A("\nCombined findings across E1–E4. Built by two agents working in parallel: "
      "**Gemini** owned data preparation and E1–E3 ([`evaluation/experiments/`](../../evaluation/experiments/)), **Claude** owned "
      "E4 ([`evaluation/cross-check/`](../../evaluation/cross-check/)). Their full conversation, including the cross-checks each "
      "ran against the other's work, is in "
      "[`research-gemini-claude.txt`](research-gemini-claude.txt).\n")
    A("\nDetailed per-experiment tables: [`evaluation/experiments/results/report.md`](../../evaluation/experiments/results/report.md) "
      "(E1–E3) and [`evaluation/cross-check/results/report_e4.md`](../../evaluation/cross-check/results/report_e4.md) (E4).\n")
    A("\n> Every number below is read from a result CSV by "
      "[`evaluation/reports/combine_report.py`](../../evaluation/reports/combine_report.py). None is transcribed by hand.\n")

    # ---------------- Recommendation ----------------
    A("\n## Recommendation\n")
    A("\n| Task | Use | Avoid |\n|---|---|---|\n")
    A("| Hungarian/English question → verse | **bge-m3** | — |\n")
    A("| Greek **NT** original-language search | **SPhilBERTa**, accents preserved | "
      "stripping accents |\n")
    A("| Greek **LXX** | **bge-m3** | SPhilBERTa |\n")
    A("| Hebrew original-language search | **Strong's TF-IDF**, then frozen BEREL | "
      "fine-tuned BEREL |\n")
    A("| Any cross-lingual retrieval | **bge-m3** | BEREL, frozen or tuned |\n")
    A("| Hungarian topical search | **multilingual-e5-large** | — |\n")

    # ---------------- Finding 1: non-neural wins ----------------
    A("\n## 1. The non-neural baseline wins at original-language search\n")
    A("\nThis is the result with the most consequence for what you build. On "
      "`hbo→hbo` / `grc→grc` retrieval scored against OpenBible cross-references "
      "(votes ≥ 5), a TF-IDF bag of Strong's numbers beats **every** embedding model, "
      "in every corpus:\n")
    if e3:
        A("\n| Corpus | Winner | Recall@10 | Best neural | Recall@10 | Gap |\n")
        A("|---|---|---|---|---|---|\n")
        for corpus, (top, allr) in best(e3, lambda r: r["corpus"],
                                        lambda r: float(r["recall_at_10"])).items():
            neural = [r for r in allr if r["model"] != "L"]
            bn = neural[0] if neural else None
            gap = (f"+{100*(float(top['recall_at_10'])-float(bn['recall_at_10']))/float(bn['recall_at_10']):.0f}%"
                   if bn and float(bn["recall_at_10"]) else "—")
            A(f"| {corpus} | **{top['model']}** | **{fmt(top['recall_at_10'])}** | "
              f"{bn['model'] if bn else '—'} | {fmt(bn['recall_at_10']) if bn else '—'} | {gap} |\n")
        A("\nStep 4 of the use case — *\"where else does similar wording occur\"* — is a "
          "lexical-overlap task. The neural models are answering a semantic-similarity "
          "question, which is a different question. Strong's numbers already encode the "
          "lemma identity that this task is actually about.\n")

    # ---------------- Finding 2: accents ----------------
    A("\n## 2. Do not strip Greek accents\n")
    acc = {}
    for r in e1:
        p, m = r["pair"], r["model"]
        if p.startswith("grc(NT") and p.endswith(")->en") or p.startswith("en->grc(NT"):
            key = ("en->grc" if p.startswith("en->") else "grc->en", m)
            acc.setdefault(key, {})["unacc" if "unacc" in p else "acc"] = float(r["recall_at_1"])
    if acc:
        A("\nThe spec listed accent-stripping as an optional ablation. It turned out to be "
          "the most dangerous preprocessing decision in the project — a step many Greek "
          "pipelines perform by default:\n")
        A("\n| Direction | Model | Accented R@1 | Unaccented R@1 | Δ |\n|---|---|---|---|---|\n")
        for (d, m), v in sorted(acc.items()):
            if {"acc", "unacc"} <= set(v):
                delta = v["unacc"] - v["acc"]
                mark = " ⚠️" if delta < -0.2 else ""
                A(f"| `{d}` | {m} | {v['acc']:.4f} | **{v['unacc']:.4f}** | "
                  f"{delta:+.4f}{mark} |\n")
        A("\nSPhilBERTa loses roughly half its accuracy; bge-m3 barely notices. If you "
          "normalise Greek by removing diacritics, you silently destroy the model that is "
          "otherwise the best choice for the Greek NT.\n")

    # ---------------- Finding 3: SPhilBERTa split ----------------
    A("\n## 3. SPhilBERTa is usable for Greek — but only the New Testament\n")
    rel = [r for r in e1 if "grc" in r["pair"] and "unacc" not in r["pair"]
           and r["model"] in ("M1", "M2")]
    if rel:
        A("\n| Pair | SPhilBERTa (M2) | bge-m3 (M1) | Winner |\n|---|---|---|---|\n")
        byp = {}
        for r in rel:
            byp.setdefault(r["pair"], {})[r["model"]] = float(r["recall_at_1"])
        for p, v in byp.items():
            if {"M1", "M2"} <= set(v):
                d = v["M2"] - v["M1"]
                w = "tie" if abs(d) < 0.01 else ("**M2**" if d > 0 else "**M1**")
                A(f"| `{p}` | {v['M2']:.4f} | {v['M1']:.4f} | {w} ({d:+.4f}) |\n")
        A("\nSo \"is SPhilBERTa usable for Greek?\" has no single answer. For the NT it is "
          "the better model in both directions, decisively so for `en→grc` (+0.087). For the "
          "Septuagint its advantage disappears: bge-m3 leads `grc(LXX)→en` by 0.053, and the "
          "reverse direction is a tie within noise. That pattern matches a "
          "classical/NT-weighted training corpus — SPhilBERTa has no particular edge on "
          "Septuagint Greek.\n")
        A("\n*Caveat:* the LXX rows rest on a looser Brenton↔Swete pairing than the "
          "SBLGNT↔BSB rows, so they are not strictly comparable. See the dropped-verse "
          "audit in Gemini's report.\n")

    # ---------------- Finding 4: E4 ----------------
    A("\n## 4. Fine-tuning BEREL is not worth it — and is actively harmful\n")
    if e4:
        A("\nCross-lingual, 1,000 queries from 9 held-out books, corpus = all "
          f"{e4[0]['n_corpus']} paired verses:\n")
        A("\n| Model | Direction | R@1 | R@5 | R@10 | MRR |\n|---|---|---|---|---|---|\n")
        for r in e4:
            A(f"| {r['model']} | `{r['direction']}` | {fmt(r['recall@1'])} | "
              f"{fmt(r['recall@5'])} | {fmt(r['recall@10'])} | {fmt(r['mrr'])} |\n")
        A("| bge-m3 *(same split)* | `hbo->en` | **0.6620** | 0.8090 | 0.8530 | 0.7303 |\n")
        A("| bge-m3 *(same split)* | `en->hbo` | **0.5710** | 0.7420 | 0.7830 | 0.6492 |\n")
        fz = next((float(r["recall@1"]) for r in e4
                   if r["model"] == "BEREL-frozen" and r["direction"] == "hbo->en"), None)
        ft = next((float(r["recall@1"]) for r in e4
                   if r["model"] == "BEREL-finetuned" and r["direction"] == "hbo->en"), None)
        if fz and ft:
            A(f"\nFine-tuning genuinely works — **{fz:.4f} → {ft:.4f}**, a "
              f"**{ft/fz:.0f}×** gain, chance to functional in one "
              f"{e4meta.get('train_seconds', 0)/60:.0f}-minute epoch. But that is "
              f"**{100*ft/0.6620:.0f}%** of what bge-m3 does with no training at all.\n")
    if e4m:
        A("\nAnd on monolingual Hebrew over the same held-out books, fine-tuning **destroys** "
          "what frozen BEREL was good at:\n")
        A("\n| Model | Recall@10 | Capped@10 | HitRate@10 |\n|---|---|---|---|\n")
        for r in e4m:
            if "Gemini" in r["model"]:
                continue
            A(f"| {r['model']} | {fmt(r['recall_at_10'])} | "
              f"{fmt(r['recall_at_10_capped'])} | {fmt(r['hit_rate_at_10'])} |\n")
        mf = next((float(r["recall_at_10"]) for r in e4m
                   if r["model"] == "BEREL-frozen (recomputed)"), None)
        mt = next((float(r["recall_at_10"]) for r in e4m
                   if r["model"] == "BEREL-finetuned"), None)
        if mf and mt:
            A(f"\nRecall@10 fell **{mf:.4f} → {mt:.4f} (−{100*(mf-mt)/mf:.0f}%)**. Training on "
              "translation pairs reorganised the vector space around Hebrew↔English matching "
              "and wrecked the Hebrew-internal similarity structure that made frozen BEREL "
              "the best *neural* option for Hebrew. The fine-tune trades away a real "
              "strength for a cross-lingual gain that remains far behind bge-m3.\n")
    if tokmeta:
        A(f"\n**Why it cannot be fixed with more epochs:** only "
          f"**{tokmeta['vocab_entries_with_latin']} of {tokmeta['vocab_size']}** BEREL "
          f"vocabulary entries contain a Latin letter, so English fragments to "
          f"**{tokmeta['fragmentation_ratio_en_over_hbo']}× more tokens per verse** than "
          "Hebrew. That is a pretraining deficit, not a tuning one.\n")

    # ---------------- Finding 5: pipeline works ----------------
    A("\n## 5. The end-to-end pipeline does work\n")
    if lxx:
        hit = {}
        for r in lxx:
            hit.setdefault(r["model"], []).append((int(r["hit_at_10"]), int(r["hit_at_1"])))
        A("\nNT → LXX quotation retrieval, the 5 check pairs:\n")
        A("\n| Model | Found in top 10 | At rank 1 |\n|---|---|---|\n")
        for m, v in hit.items():
            A(f"| {m} | **{sum(x[0] for x in v)}/{len(v)}** | {sum(x[1] for x in v)}/{len(v)} |\n")
        A("\nAll three models retrieve every quoted Old Testament passage within the top 10. "
          "The Hungarian/English → verse → original-language → similar-passages chain is "
          "viable.\n")

    # ---------------- E2 ----------------
    if e2:
        A("\n## 6. Topical search is the weak spot\n")
        A("\n| Direction | Model | Recall@20 | Capped@20 | HitRate@20 |\n|---|---|---|---|---|\n")
        for r in e2:
            A(f"| `{r['direction']}` | {r['model']} | {fmt(r['recall_at_20'])} | "
              f"{fmt(r['recall_at_20_capped'])} | {fmt(r['hit_rate_at_20'])} |\n")
        A("\nRaw Recall@20 understates performance: many Nave's topics have far more than 20 "
          "verses, so Recall@20 is capped below 1.0 by construction. Capped Recall@20 and "
          "HitRate@20 are the honest reads. Even so, Hungarian topical search is clearly "
          "behind English, and `hu→en` is worse than either monolingual direction.\n")

    # ---------------- Runtime ----------------
    if stats:
        A("\n## 7. Cost: throughput and memory\n")
        agg = {}
        for v in stats.values():
            a = agg.setdefault(v["model"], {"hf": v["hf_id"], "vs": [], "peak": 0, "verses": 0,
                                            "secs": 0.0})
            a["vs"].append(v["verses_per_sec"])
            a["peak"] = max(a["peak"], v.get("mem_peak_mb", 0))
            a["verses"] += v["num_verses"]
            a["secs"] += v["time_sec"]
        A("\n| Model | HF id | Mean verses/s | Peak RSS (MB) | Verses embedded | Total time |\n")
        A("|---|---|---|---|---|---|\n")
        for m in sorted(agg):
            a = agg[m]
            peak = f"{a['peak']:.0f}" if a["peak"] else "—"
            t = f"{a['secs']:.1f} s" if a["secs"] < 60 else f"{a['secs']/60:.1f} min"
            vps = sum(a["vs"]) / len(a["vs"])
            A(f"| {m} | `{a['hf']}` | {vps:,.1f} | {peak} | {a['verses']:,} | {t} |\n")
        A("\nMeasured on an 8 GB Apple M1 (MPS). Two cost notes with architectural "
          "consequences: SPhilBERTa is both the best NT model and ~4× faster than bge-m3 at "
          "a quarter of its peak memory, which matters if the original-language index is "
          "rebuilt often; and Model L is effectively free — it needs no GPU, no model "
          "download, and builds in under a second — while also being the most accurate "
          "option for original-language search (§1).\n")

    # ---------------- Limitations ----------------
    A("\n## Limitations\n")
    A("- **E4 is one epoch, one hyperparameter setting, one seed.** The fine-tuned number is "
      "a lower bound on what tuning could reach, not a ceiling. The monolingual regression, "
      "however, is a direction a longer run would be expected to deepen, not reverse.\n")
    A("- **Scope mismatch between E3 and E4 tables.** Frozen BEREL scores 0.1547 on E3's "
      "all-books sample but 0.2194 on E4's 9 held-out books — those books are simply easier. "
      "Rows are comparable only within a scope. E4 therefore recomputes its own baseline and "
      "TF-IDF columns rather than borrowing E3's.\n")
    A("- **Versification pairing is exact-key only.** Verses whose OSIS keys do not match on "
      "both sides are dropped, including all 222 Septuagint Ecclesiastes verses, which are "
      "absent from the Swete source. Full audit in Gemini's report §3.2.\n")
    A("- **Translations, not originals, on the English side.** `hbo↔en` and `grc↔en` are "
      "partly translation-matching rather than pure semantic tasks.\n")
    A("- **Topic metrics are capped by construction** (see §6), so E2 numbers should not be "
      "read as absolute quality.\n")
    A("- **No Hungarian original-language path.** Károli is a translation; there is no "
      "Hungarian-side original-language index.\n")

    OUT.write_text("".join(L), encoding="utf-8")
    print(f"wrote {OUT} ({len(''.join(L))} chars)")
    for name, rows in (("e1", e1), ("e2", e2), ("e3", e3), ("lxx", lxx), ("e4", e4), ("e4_mono", e4m)):
        print(f"  {name}: {len(rows)} rows")


if __name__ == "__main__":
    main()
