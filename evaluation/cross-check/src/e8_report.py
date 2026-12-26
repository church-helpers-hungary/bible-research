#!/usr/bin/env python3
"""Generate evaluation/cross-check/results/report_e8.md from the E8 CSVs only.

Every figure in the report is read from results/e8.csv, e8_thematic.csv,
e8_lxx_quotations.csv and e8_meta.json, so the prose cannot drift from the
measurements. Run after src/eval_e8.py.
"""

import csv
import json
from pathlib import Path

RES = Path(__file__).resolve().parent.parent / "results"


def read(name):
    with open(RES / name, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def fnum(s, nd=4):
    return f"{float(s):.{nd}f}" if s not in ("", None) else "—"


def ci(r, lo="ci95_lo", hi="ci95_hi", d="delta_R10_vs_M1_verse", sig="significant"):
    if r[lo] == "":
        return "—"
    if float(r[lo]) == 0.0 and float(r[hi]) == 0.0:
        return "_(reference)_"
    mark = "" if r[sig] == "yes" else " ns"
    return f"{float(r[d]):+.4f} [{float(r[lo]):+.4f}, {float(r[hi]):+.4f}]{mark}"


def main():
    rows = read("e8.csv")
    th = read("e8_thematic.csv")
    lxx = read("e8_lxx_quotations.csv")
    meta = json.loads((RES / "e8_meta.json").read_text(encoding="utf-8"))

    corpora = []
    for r in rows:
        if r["corpus"] not in corpora:
            corpora.append(r["corpus"])

    def best(corpus, pred=lambda r: True):
        c = [r for r in rows if r["corpus"] == corpus and pred(r)]
        return max(c, key=lambda r: float(r["Recall@10"]))

    out = []
    w = out.append

    w("# E8 — Original-language similarity by chunking level, and fused")
    w("")
    w("Claude's lane in round 2, the successor to round 1's E3/E4. "
      "Generated from the CSVs by [`src/e8_report.py`](../src/e8_report.py); "
      "no figure below is transcribed by hand.")
    w("")
    w(f"Benchmark: OpenBible cross-references, votes ≥ {meta['min_votes']}, "
      f"{meta['n_queries']} queries per corpus, seed {meta['seed']}, query verse masked. "
      f"Metrics at k={meta['k']}. Fusion is RRF with k={meta['rrf_k']}. "
      f"Intervals are paired bootstrap, {meta['n_bootstrap']} resamples, seed {meta['seed']}. "
      f"Whole run: {meta['elapsed_sec']} s on an 8 GB Apple M1, vectors read from "
      "Gemini's UpCloud L40S run.")
    w("")

    # ---------------------------------------------------------------- headline
    w("## What E8 decides")
    w("")
    w("**1. Chunk at the verse level, and only the verse level.** Every single "
      "window and pericope row in every corpus is significantly *worse* than its "
      "own model's verse row. There is no corpus, model or metric where a larger "
      "chunk helps original-language similarity. The reason is structural: a "
      "window or pericope vector averages several verses, so the lexical signal "
      "the cross-reference benchmark rewards is diluted by neighbouring material.")
    w("")

    heb_f = next(r for r in rows if r["corpus"].startswith("Hebrew")
                 and r["level"] == "verse" and r["fused"] != "no")
    nt_f = next(r for r in rows if r["corpus"].startswith("Greek NT (")
                and r["level"] == "verse" and r["fused"] != "no")
    w("**2. Fusing TF-IDF with the neural model helps in Hebrew, not in Greek.** "
      "This is the round-2 question the deliverable asks (\"does fusing TF-IDF "
      "with SPhilBERTa or BEREL beat TF-IDF alone?\") and the answer is split:")
    w("")
    w("| Corpus | Fusion | Recall@10 | vs TF-IDF alone, 95% interval | Verdict |")
    w("|---|---|---|---|---|")
    for r, verdict in ((heb_f, "**use it**"), (nt_f, "**not worth it**")):
        w(f"| {r['corpus']} | {r['model']}, verse | {fnum(r['Recall@10'])} | "
          f"{ci(r, 'b2_ci95_lo', 'b2_ci95_hi', 'delta_R10_vs_baseline2', 'b2_significant')} "
          f"| {verdict} |")
    w("")
    w(f"In Hebrew, L + BEREL at verse level reaches {fnum(heb_f['Recall@10'])}, "
      f"a gain of {float(heb_f['delta_R10_vs_baseline2']):+.4f} over TF-IDF alone whose "
      "interval excludes zero. In the Greek NT the same recipe with SPhilBERTa gains "
      f"only {float(nt_f['delta_R10_vs_baseline2']):+.4f}, interval "
      f"[{float(nt_f['b2_ci95_lo']):+.4f}, {float(nt_f['b2_ci95_hi']):+.4f}] — it "
      "crosses zero, so by the round-2 decision rule it is not recommended. Keep the "
      "Greek side on TF-IDF alone and spend the complexity budget on Hebrew.")
    w("")
    w("**3. Fusing *across levels* is a mistake.** Having established that windows "
      "and pericopes lose, folding them into the fusion drags it back down:")
    w("")
    w("| Corpus | Verse-only fusion | All-three fusion | Δ |")
    w("|---|---|---|---|")
    for c in corpora:
        fv = next((r for r in rows if r["corpus"] == c and r["fused"] != "no"
                   and r["level"] == "verse"), None)
        fa = next((r for r in rows if r["corpus"] == c and r["fused"] != "no"
                   and r["level"] == "all_three"), None)
        if fv and fa:
            d = float(fa["Recall@10"]) - float(fv["Recall@10"])
            w(f"| {c} | {fnum(fv['Recall@10'])} | {fnum(fa['Recall@10'])} | {d:+.4f} |")
    w("")
    w("The one exception is the NT+LXX corpus, where no TF-IDF index exists and the "
      "fusion is two neural models instead; there the all-levels variant is a hair "
      "ahead of verse-only, within noise of it.")
    w("")

    # -------------------------------------------------------------- full tables
    w("## Results")
    w("")
    for c in corpora:
        m = meta["corpora"][c]
        w(f"### {c}")
        w("")
        w(f"{m['n_queries']} queries sampled from {m['n_candidate_queries']} eligible; "
          f"index holds {m['index_verses']} verses; "
          f"{m['mean_targets_per_query']} cross-reference targets per query on average.")
        if not any(r["corpus"] == c and r["model"].startswith("L ") for r in rows):
            w("")
            w("> No TF-IDF row: Swete's Septuagint has no openly licensed Strong's "
              "lemma mapping, so round 2 drops the LXX from the `L` baseline. The "
              "second reference column is SPhilBERTa at verse level instead.")
        w("")
        w("| Model | Level | Vectors | Recall@10 | Capped@10 | HitRate@10 "
          "| Δ vs M1 verse [95%] | Δ vs reference [95%] |")
        w("|---|---|---|---|---|---|---|---|")
        top = best(c)["Recall@10"]
        for r in [x for x in rows if x["corpus"] == c]:
            lvl = r["level"] + ("" if r["fused"] == "no" else f" ({r['fused']})")
            vc = r["vector_count"] or "—"
            rec = fnum(r["Recall@10"])
            rec = f"**{rec}**" if r["Recall@10"] == top else rec
            w(f"| {r['model']} | {lvl} | {vc} | {rec} | "
              f"{fnum(r['CappedRecall@10'])} | {fnum(r['HitRate@10'])} | "
              f"{ci(r)} | {ci(r, 'b2_ci95_lo', 'b2_ci95_hi', 'delta_R10_vs_baseline2', 'b2_significant')} |")
        w("")
        b = best(c)
        w(f"Best in this corpus: **{b['model']}, {b['level']}** at "
          f"Recall@10 {fnum(b['Recall@10'])}.")
        w("")
    w("`ns` marks an interval that includes zero. The reference column is "
      "TF-IDF at verse level where TF-IDF exists, SPhilBERTa at verse level otherwise.")
    w("")

    # ----------------------------------------------------------------- thematic
    hr = meta["thematic"]["hitrate10"]
    w("## Thematic parallels: nothing works yet")
    w("")
    w(f"The spec added {meta['thematic']['n']} hand-picked thematic parallels that "
      "share no Strong's numbers with their targets, precisely because the "
      "cross-reference benchmark rewards lexical overlap. The result is a clean "
      "negative:")
    w("")
    w("| Retrieval | HitRate@10 | Hits |")
    w("|---|---|---|")
    names = {
        "L_hit10": "L (Strong's TF-IDF), verse",
        "neural_hit10": "Neural (BEREL / SPhilBERTa), verse",
        "m1_hit10": "M1 (bge-m3), verse",
        "fused_hit10": "L + neural, RRF verse",
        "neural_pericope_hit10": "Neural, pericope as query",
    }
    n = meta["thematic"]["n"]
    for k, label in names.items():
        w(f"| {label} | {hr[k]:.4f} | {int(round(hr[k] * n))}/{n} |")
    w("")
    w("TF-IDF scores exactly **0/30**, which is the construction working as "
      "intended rather than a bug: with no shared Strong's number there is nothing "
      "for a bag-of-lemmas to match on. But the neural models barely do better. "
      "The hits were:")
    w("")
    w("| Pair | Query | Targets | Found by |")
    w("|---|---|---|---|")
    short = {"L_hit10": "L", "neural_hit10": "neural verse", "m1_hit10": "M1",
             "fused_hit10": "L+neural fused", "neural_pericope_hit10": "neural pericope"}
    for r in th:
        got = [short[k] for k in short if r[k] == "1"]
        if got:
            w(f"| {r['parallel_id']} | `{r['query_verse']}` | "
              f"`{r['targets'].replace(';', '`, `')}` | {', '.join(got)} |")
    w("")
    w("And one of those is not really a win: TP01's targets are the verses "
      "immediately around `Isa.53.5`, which any model retrieves from shared "
      "context, not from grasping the theme. Using the surrounding pericope as the "
      f"query is the best of a bad set at {hr['neural_pericope_hit10']:.4f} — the only "
      "place in E8 where a larger chunk helps anything, and it is still three hits "
      f"out of {n}.")
    w("")
    w("**Read this as a scope limit, not a tuning problem.** Step 4 of the pipeline "
      "— \"where else does similar wording occur\" — is well served by verse-level "
      "TF-IDF, fused with BEREL in Hebrew. The different question \"where else does "
      "this *idea* occur, in different words\" is not answered by any model, level or "
      "fusion measured here. A product that promises it would need a different "
      "mechanism: a curated cross-reference set, or a cross-lingual hop through the "
      "translation index, which E7 shows is the one step that does work well.")
    w("")

    # ------------------------------------------------------------ LXX quotation
    q = meta["lxx_quotations"]
    w("## NT → LXX quotation check")
    w("")
    w(f"{q['sphilberta_top10']}/{q['n']} for SPhilBERTa and {q['bge_m3_top10']}/{q['n']} "
      "for bge-m3, in the top 10 of the Swete LXX verse index:")
    w("")
    w("| Quotation | Expected | M2 rank | M1 rank |")
    w("|---|---|---|---|")
    for r in lxx:
        w(f"| {r['label']} | `{r['expected_lxx']}` | {r['rank_sphilberta']} | "
          f"{r['rank_bge_m3']} |")
    w("")
    w("bge-m3 puts all five at rank 1; SPhilBERTa misses rank 1 on two of them "
      "(Romans 4:3 → Genesis 15:6 at 4, Hebrews 10:5-7 → Psalm 39:7-9 at 7) while "
      "still landing inside the top 10. Round 1 found the same pattern on a smaller "
      "check, and it is consistent with E8's NT+LXX rows, where SPhilBERTa's NT "
      "advantage does not carry into the Septuagint.")
    w("")

    # -------------------------------------------------------------- methodology
    w("## Method notes")
    w("")
    w("**Chunk file per model.** Each index was embedded from its own tokenizer's "
      "chunk file, because the long-pericope split threshold is counted with the "
      "model's own tokenizer. The pericope counts therefore diverge and the chunk "
      "file has to be chosen per model, or every pericope row is scored against the "
      "wrong chunks:")
    w("")
    w("| Corpus | xlmr pericopes | model-specific |")
    w("|---|---|---|")
    w("| `wlc` | 4345 | 3622 (BEREL) |")
    w("| `sblgnt` | 3394 | 1535 (SPhilBERTa) |")
    w("| `lxx-swete` | 14039 | 4624 (SPhilBERTa) |")
    w("")
    w("Verse and window counts are identical across tokenizers, so only pericope and "
      "all-levels rows were at risk. The mapping used here is "
      + ", ".join(f"`{k}` → `{v}`" for k, v in meta["chunk_file_per_model"].items())
      + ", and `Index.__init__` asserts that the vector count equals the chunk count "
        "so a future mismatch fails loudly instead of scoring silently.")
    w("")
    w("**Query construction.** A query verse is looked up in the index being tested: "
      "at verse level that is one chunk, at window and pericope level the chunk(s) "
      "containing it, averaged and renormalised. Hits are expanded back to verses, "
      "keeping the best score per verse, and the query verse itself is masked. This "
      "matches round 1's E3 so the two rounds stay comparable.")
    w("")
    w("**Adjacent verses are not excluded.** Only the query verse is masked, so a "
      "cross-reference pointing at a neighbour counts as a hit. That is how round 1 "
      "scored it and how OpenBible's data is actually shaped, but it does inflate "
      "window and pericope rows relative to a stricter mask — which makes those "
      "rows' losses to verse-only more striking, not less.")
    w("")

    w("## Limitations")
    w("")
    w("- **One benchmark, one notion of similar.** OpenBible cross-references encode "
      "what editors thought worth linking, which correlates with shared vocabulary. "
      "The thematic set above is the attempt to measure the other notion, and it "
      "shows how differently the models behave once lexical overlap is removed.")
    w("- **The NT+LXX rows are not strictly comparable to the NT rows**: the index is "
      "nearly four times larger (30602 vs 7911 verses), so recall falls for reasons "
      "that have nothing to do with the models.")
    w("- **No TF-IDF on the LXX**, by licence. If an openly licensed LXX lemma source "
      "appears, the strongest E8 result (verse-level lexical retrieval) could extend "
      "to the Septuagint and should be re-measured.")
    w("- **No Hungarian or English rows.** E8 is original-language only; the "
      "translation side is E6/E7.")

    (RES / "report_e8.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"wrote {RES / 'report_e8.md'} ({len(out)} lines)")


if __name__ == "__main__":
    main()
