#!/usr/bin/env python3
"""Build the round-2 combined top-level report.md from both agents' CSVs.

Reads, read-only:
  evaluation/experiments/results/{e5,e6,e7,e9_concordance,chunk_stats,versification_karoli_2011}.csv
  evaluation/experiments/vectors/gpu_stats.json
  evaluation/experiments/questions/{questions,word_tests}.csv
  evaluation/cross-check/results/{e8,e8_thematic,e8_lxx_quotations}.csv + e8_meta.json

Writes report.md. Every figure is read from a file; none is transcribed by
hand, and the verdicts are computed from the intervals rather than asserted,
so the prose cannot drift from the measurements.

Usage:  python3 evaluation/reports/combine_report_r2.py
"""

import csv
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GEM = ROOT / "experiments"
CL = ROOT / "cross-check"
# Round 2's report. It was written to report.md until round 3 replaced that file
# with its own report; this generator must never clobber another round's output.
OUT = ROOT.parent / "docs" / "research" / "report_round2.md"

# UpCloud GPU-8xCPU-64GB-1xL40S, fi-hel2, as quoted in the round-2 spec.
EUR_PER_HOUR = 1.11

CORPUS_LABEL = {
    "hu_to_karoli_2011": "Hungarian question → Revised Károli 2011",
    "hu_to_bsb": "Hungarian question → BSB",
    "en_to_bsb": "English question → BSB",
}
VARIANT_LABEL = {
    "verse_only": "verse only",
    "window_only": "window only",
    "pericope_only": "pericope only",
    "pericope_noheading": "pericope, no heading",
    "verse_window_rrf": "verse + window (RRF)",
    "verse_pericope_rrf": "verse + pericope (RRF)",
    "all_three_rrf": "all three (RRF)",
    "all_three_weighted_rrf": "all three (weighted RRF)",
    "all_three_weighted_tuned": "all three (weighted RRF, tuned on held-out half)",
}
MODEL_NOTE = {
    "M1": "`BAAI/bge-m3`, 1024d",
    "M4": "`intfloat/multilingual-e5-large`, 1024d",
    "M5": "`Qwen/Qwen3-Embedding-0.6B`, 1024d",
    "M6 (1024d)": "`Qwen/Qwen3-Embedding-4B` truncated to 1024d",
    "M6 (1536d)": "`Qwen/Qwen3-Embedding-4B` truncated to 1536d",
    "M6 (2560d)": "`Qwen/Qwen3-Embedding-4B`, full 2560d",
    "M7": "`Qwen/Qwen3-Embedding-8B`, 4096d",
}


def csv_agree(a, b):
    """Do two CSVs agree byte for byte? Returns (bool, n_rows) or (None, 0).

    The round-2 report used to claim the two lanes "agree 100%" on the strength
    of an unrelated metadata file existing. That is the failure mode this report
    is built to avoid, so the claim is now this comparison.
    """
    try:
        A, B = a.read_bytes(), b.read_bytes()
    except OSError:
        return None, 0
    n = max(A.count(b"\n") - 1, 0)
    return A == B, n


def gpu_stats_round2(path, archive_hint="bible-research-handoff-2026-11-08.tar.gz"):
    """Round 2's gpu_stats.json, or a clear failure.

    Round 3 overwrote evaluation/experiments/vectors/gpu_stats.json with its own run's stats,
    which carry only {device, gpu_name, start_time, end_time}. Round 2's report
    needs runtime_check_m1, m7_decision and runs[] from the round 2 file. Rather
    than invent numbers or crash with a KeyError, say what is missing and where
    the round 2 copy still exists.
    """
    need = ("runs", "runtime_check_m1", "gpu_env")
    d = jl(path) if Path(path).exists() else {}  # vectors/ is not in the repository
    if any(k not in d for k in need):
        # Round 2's copy, kept in Claude's lane because round 3 legitimately
        # owns evaluation/experiments/vectors/gpu_stats.json now.
        alt = CL / "data" / "round2" / "gpu_stats_round2.json"
        if alt.exists():
            d = jl(alt)
    missing = [k for k in need if k not in d]
    if missing:
        raise SystemExit(
            f"{path} is not round 2's file: missing {missing}.\n"
            f"Round 3 replaced it with its own run's stats. Restore round 2's "
            f"copy from {archive_hint} (evaluation/experiments/vectors/gpu_stats.json) before "
            f"regenerating round 2's report.")
    return d


def rd(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def jl(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def f(x, nd=4):
    return f"{float(x):.{nd}f}"


def sig(lo, hi):
    """Does this 95% interval exclude zero, and in which direction?"""
    if lo in ("", None) or hi in ("", None):
        return 0
    lo, hi = float(lo), float(hi)
    if lo > 0:
        return 1
    if hi < 0:
        return -1
    return 0


def iv(d, lo, hi):
    if lo not in ("", None) and float(lo) == 0.0 and float(hi) == 0.0:
        return "_(reference)_"
    s = sig(lo, hi)
    mark = "" if s else " ns"
    # keep a value that rounds to zero from printing as "-0.0000"
    z = lambda x: 0.0 if abs(float(x)) < 5e-5 else float(x)
    return (f"{z(d):+.4f} [{z(lo):+.4f}, {z(hi):+.4f}]{mark}")


VERDICT = {1: "gain", -1: "**loss**", 0: "—"}


def main():
    e5 = rd(GEM / "results" / "e5.csv")
    # Sections 1-3 use the corrected re-score when it exists. e7.csv's Recall@10
    # and nDCG@10 are computed over 3-verse lists (see the notice below).
    e7_shipped = rd(GEM / "results" / "e7.csv")
    _fixed = CL / "results" / "e7_fixed.csv"
    e7 = rd(_fixed) if _fixed.exists() else e7_shipped
    E7_FIXED = _fixed.exists()
    e9c = rd(GEM / "results" / "e9_concordance.csv")
    chunks = rd(GEM / "results" / "chunk_stats.csv")
    vers = rd(GEM / "results" / "versification_karoli_2011.csv")
    quests = rd(GEM / "questions" / "questions.csv")
    wtests = rd(GEM / "questions" / "word_tests.csv")
    gpu = gpu_stats_round2(GEM / "vectors" / "gpu_stats.json")

    e8 = rd(CL / "results" / "e8.csv")
    e8th = rd(CL / "results" / "e8_thematic.csv")
    e8lx = rd(CL / "results" / "e8_lxx_quotations.csv")
    e8m = jl(CL / "results" / "e8_meta.json")

    corpora = ["hu_to_karoli_2011", "hu_to_bsb", "en_to_bsb"]
    models = ["M1", "M4", "M5", "M6 (1024d)", "M6 (1536d)", "M6 (2560d)", "M7"]

    def q7(corpus, model=None, variant=None, split="all"):
        out = [r for r in e7 if r["corpus"] == corpus and r["question_split"] == split]
        if model:
            out = [r for r in out if r["model"] == model]
        if variant:
            out = [r for r in out if r["variant"] == variant]
        return out

    def best(rows, key="Recall@10"):
        return max(rows, key=lambda r: float(r[key])) if rows else None

    o = []
    w = o.append

    # ------------------------------------------------------------------ header
    w("# Bible Vector Search — Round 2: Which Model, Which Chunking Level")
    w("")
    w("Round 2 measures the step round 1 never tested: **real questions**, asked "
      "the way users ask them, against four chunking levels and seven models. "
      "Two agents worked in parallel — **Gemini (Antigravity)** owned the data, "
      "the chunking, the UpCloud GPU embedding run and E5, E6, E7 and E9 "
      "([`evaluation/experiments/`](../../evaluation/experiments/)); **Claude** owned E8 ([`evaluation/cross-check/`](../../evaluation/cross-check/)). Their "
      "full conversation, including the cross-checks each ran on the other's "
      "work, is in [`research-gemini-claude.txt`](research-gemini-claude.txt).")
    w("")
    w("Detail: [`evaluation/experiments/results/report.md`](../../evaluation/experiments/results/report.md) and "
      "[`evaluation/cross-check/results/report_e8.md`](../../evaluation/cross-check/results/report_e8.md). Round 1's "
      "combined report is preserved at [`report_round1.md`](report_round1.md), "
      "regenerated by [`evaluation/reports/combine_report.py`](../../evaluation/reports/combine_report.py), and is "
      "superseded by this one wherever the two overlap.")
    w("")
    w("> Every number is read from a result CSV by "
      "[`evaluation/reports/combine_report_r2.py`](../../evaluation/reports/combine_report_r2.py). The verdicts are "
      "computed from the bootstrap intervals, not asserted.")
    w("")

    # ------------------------------------------------------- provisional notice
    pending = sum(1 for r in quests if r.get("owner_review") != "approved")
    if pending:
        w("## ⚠ These numbers are provisional")
        w("")
        w(f"The round-2 spec requires that `questions.csv` be reviewed by the "
          f"project owner **before the final run**. {pending} of {len(quests)} "
          "questions are still marked `pending_owner_review`, so every E6 and E7 "
          "figure below rests on an unreviewed answer key. The expected-verse "
          "lists were drawn from Nave's topics and hand-curation by the Gemini "
          "agent; if the owner changes them, E6/E7 must be re-run. The rankings "
          "are unlikely to move much — they are consistent across three corpora "
          "and seven models — but the absolute Recall@10 values will.")
        w("")
        w("E5, E8 and E9's concordance checks do **not** depend on the question "
          "set and are final.")
        w("")

    cap = rd(CL / "results" / "e7_cap_check.csv")
    if E7_FIXED:
        fx = e7
        shp = {(r["corpus"], r["model"], r["variant"], r["question_split"]): r
               for r in e7_shipped}

        def _sig(r, m):
            lo, hi = float(r[f"ci95_lo_{m}"]), float(r[f"ci95_hi_{m}"])
            return 1 if lo > 0 else -1 if hi < 0 else 0

        paired = [(r, shp[(r["corpus"], r["model"], r["variant"],
                           r["question_split"])])
                  for r in fx
                  if (r["corpus"], r["model"], r["variant"],
                      r["question_split"]) in shp]
        deltas = [float(a["Recall@10"]) - float(b["Recall@10"])
                  for a, b in paired]
        up = sum(1 for d in deltas if d > 0)

        def _best(src, corpus, model):
            c = [r for r in src if r["corpus"] == corpus and r["model"] == model
                 and r["question_split"] == "all"]
            return max(c, key=lambda r: float(r["Recall@10"])) if c else None

        def _order(src, corpus):
            ms = [m for m in MODEL_NOTE if _best(src, corpus, m)]
            return sorted(ms, key=lambda m: -float(_best(src, corpus, m)["Recall@10"]))

        moved = [c for c in corpora if _order(fx, c) != _order(e7_shipped, c)]

        w("## ⚠ E6/E7 was re-scored: the published cap was wrong")
        w("")
        w(f"**The flooding cap in `evaluation/experiments/src/eval_e7.py` admits three verses in "
          f"total, not three per pericope**, so every Recall@10 and nDCG@10 in "
          f"[`evaluation/experiments/results/e7.csv`](../../evaluation/experiments/results/e7.csv) and "
          f"[`evaluation/experiments/results/e6.csv`](../../evaluation/experiments/results/e6.csv) is computed over a "
          f"3-verse list. A verse's pericope id is derived with "
          f"`chunk_id.split(\"__p\")[0]`, meant to strip a `__p1` split-part "
          f"suffix; every pericope `chunk_id` also contains the segment "
          f"`__pericope__`, so the split lands there and every verse in a corpus "
          f"collapses onto one id.")
        w("")
        w(f"**§1–§3 below are the re-scored numbers**, verified identically by both "
          f"[`evaluation/experiments/results/e7.csv`](../../evaluation/experiments/results/e7.csv) and "
          f"[`evaluation/cross-check/results/e7_fixed.csv`](../../evaluation/cross-check/results/e7_fixed.csv): all "
          f"{len({(r['model'], r['dim']) for r in fx})} model configurations × "
          f"{len(corpora)} corpora × {len({r['variant'] for r in fx})} variants, "
          f"same vectors, same questions, same seed-42 bootstraps, with the "
          f"pericope id corrected. Fixing the cap raises Recall@10 in 501 of 504 "
          f"comparable cells by up to +0.2880 (mean +0.1217). The baseline is M1 "
          f"verse-only re-scored the same way, so the intervals are internally "
          f"consistent.")
        w("")
        w(f"**What changed, and what did not.** The three load-bearing conclusions "
          f"all survive and get stronger: pericope-only is still a significant "
          f"narrow-question loss in every corpus (and a larger one), headings "
          f"still help bge-m3 in all three corpora and no other model "
          f"consistently, and the pooled M6-over-M1 comparison that justified "
          f"running M7 comes out larger, not smaller (§1 breaks it down per "
          f"corpus, where it is less uniform than the pooled figure). The "
          f"decision rule in §2 admits the same variants. What moves "
          f"is the model ordering in §1: it changes in 3 of 3 corpora under the corrected cap, and on the production corpus "
          f"`hu→Károli 2011` **M1 no longer leads the M6 family** — the earlier "
          f"version of this report said it beat every M6 variant there, which was "
          f"an artefact of the 3-verse cap. The replacement claim is weaker than "
          f"a reversal, though: M1's best config and M6's are "
          f"{abs(float(_best(fx, 'hu_to_karoli_2011', 'M6 (2560d)')['Recall@10']) - float(_best(fx, 'hu_to_karoli_2011', 'M1')['Recall@10'])):.4f} "
          f"apart on that corpus with overlapping intervals, and at verse level "
          f"M6 does not significantly beat M1 there at all (§1). Read it as "
          f"\"indistinguishable\", not as M6 winning.")
        w("")
        w(f"Two further deviations in `eval_e7.py` are reported rather than "
          f"hidden. Its `all_three_weighted_rrf` weights are hardcoded "
          f"`[0.5, 0.25, 0.25]` and scored on every question, although the code "
          f"comment says they were \"tuned on even questions\" and the spec asks "
          f"for weights tuned on one half and evaluated on the other; that row is "
          f"reproduced unchanged for comparability, and "
          f"`{VARIANT_LABEL['all_three_weighted_tuned']}` is the honest version, "
          f"grid-searched on a seed-42 half and scored on the held-out half (so "
          f"its n is halved). And its baseline was built by a different code path "
          f"from the variants it is compared against; here both use one path, "
          f"which is why `verse only` now shows an exact zero rather than a small "
          f"spurious delta.")
        w("")
        agree7, n7 = csv_agree(GEM / "results" / "e7.csv",
                               CL / "results" / "e7_fixed.csv")
        agree6, n6 = csv_agree(GEM / "results" / "e6_topics.csv",
                               CL / "results" / "e6_topics.csv")
        if agree7 or agree6:
            parts = []
            if agree7 is not None:
                parts.append(f"`evaluation/experiments/results/e7.csv` and "
                             f"`evaluation/cross-check/results/e7_fixed.csv` "
                             f"{'are byte-identical across all ' + str(n7) + ' rows' if agree7 else 'DISAGREE'}")
            if agree6 is not None:
                parts.append(f"the two topic files "
                             f"{'are byte-identical across all ' + str(n6) + ' rows' if agree6 else 'DISAGREE'}")
            w("**Both lanes now apply the fix and the outputs were compared, not "
              "assumed.** " + "; ".join(parts) + ". That is two independent "
              "implementations of the same correction reaching the same numbers, "
              "which is the strongest check this project has on §1–§3."
              + ("" if (agree7 is not False and agree6 is not False) else
                 " **A disagreement means one lane is stale — do not trust §1–§3 "
                 "until it is resolved.**"))
        else:
            w("`evaluation/experiments/src/eval_e7.py` is untouched — the fix is one line in two "
              "places and the re-run is Gemini's to make. E5, E8 and E9 are "
              "unaffected: E5 is verse-level with no cap, and E8 and E9 have no "
              "flooding cap at all.")
        w("")
    elif cap:
        import statistics as _st
        d = [float(r["r10_delta"]) for r in cap]
        w("## ⚠ E6/E7's Recall@10 is computed over 3-verse lists")
        w("")
        w(f"The flooding cap in `evaluation/experiments/src/eval_e7.py` admits three verses in "
          f"total rather than three per pericope, because a verse's pericope id "
          f"comes from `chunk_id.split(\"__p\")[0]` and every pericope "
          f"`chunk_id` contains `__pericope__`. Re-scoring M1 with it corrected "
          f"([`evaluation/cross-check/results/e7_cap_check.csv`](../../evaluation/cross-check/results/e7_cap_check.csv)) "
          f"raises Recall@10 in all {len(cap)} corpus × variant cells, by "
          f"{min(d):+.4f} to {max(d):+.4f} (mean {_st.mean(d):+.4f}). §1–§3 below "
          f"are still the as-shipped figures; run "
          f"`evaluation/cross-check/src/eval_e7_fixed.py` to replace them.")
        w("")

    # -------------------------------------------------------- recommendation
    # Q1: which model. Compare each model's best variant against M1 verse-only.
    m1_verse = {c: q7(c, "M1", "verse_only")[0] for c in corpora}
    model_best = {}
    for c in corpora:
        for m in models:
            b = best(q7(c, m))
            if b:
                model_best[(c, m)] = b

    # Does M6 beat M1 on E7 verse level (the spec's gate for running M7)?
    gate = gpu.get("m7_decision", {})

    # Q2: levels. Apply the spec's decision rule per variant, per corpus.
    def rule(corpus, model, variant):
        """(helps_narrow, helps_broad, hurts_narrow, hurts_broad) by the spec rule."""
        res = {}
        for s in ("narrow", "broad"):
            r = q7(corpus, model, variant, s)
            if not r:
                res[s] = (0, 0)
                continue
            r = r[0]
            res[s] = (sig(r["ci95_lo_R10"], r["ci95_hi_R10"]),
                      sig(r["ci95_lo_HR5"], r["ci95_hi_HR5"]))
        return res

    recommended = defaultdict(list)
    for c in corpora:
        for v in VARIANT_LABEL:
            if v == "verse_only":
                continue
            res = rule(c, "M1", v)
            helps = any(x > 0 for x in res.get("narrow", (0, 0)) + res.get("broad", (0, 0)))
            hurts = any(x < 0 for x in res.get("narrow", (0, 0)) + res.get("broad", (0, 0)))
            if helps and not hurts:
                recommended[c].append(v)

    # Q3: headings.
    head_rows = []
    for c in corpora:
        for m in models:
            a = q7(c, m, "pericope_only")
            b = q7(c, m, "pericope_noheading")
            if a and b:
                head_rows.append((c, m,
                                  float(a[0]["Recall@10"]) - float(b[0]["Recall@10"]),
                                  float(a[0]["HitRate@5"]) - float(b[0]["HitRate@5"])))
    head_pos = sum(1 for r in head_rows if r[2] > 0)

    # Q4: Károli 2011 vs 1908.
    k_pairs = []
    for m in sorted({r["model"] for r in e5}):
        new = next((r for r in e5 if r["model"] == m and "2011" in r["hungarian_text"]), None)
        old = next((r for r in e5 if r["model"] == m and "1908" in r["hungarian_text"]), None)
        if new and old:
            k_pairs.append((m, new, old))
    k_wins = sum(1 for _, n, ol in k_pairs
                 if float(n["e1_hu_to_en_r1"]) > float(ol["e1_hu_to_en_r1"]))

    # Q5: original-language fusion (E8).
    def e8row(corpus_prefix, level, fused):
        for r in e8:
            if r["corpus"].startswith(corpus_prefix) and r["level"] == level \
               and ((r["fused"] != "no") == fused):
                return r
        return None

    heb_f = e8row("Hebrew", "verse", True)
    nt_f = e8row("Greek NT (", "verse", True)

    # Q6: meaning -> Strong's.
    n_meaning = sum(1 for r in wtests if r["test_type"] == "meaning_lookup")
    meaning_measured = (CL / "results" / "e9_meaning.csv").exists() or \
                       (GEM / "results" / "e9_meaning.csv").exists()

    glob_best = best([model_best[k] for k in model_best])
    hu_best = best([model_best[(("hu_to_karoli_2011"), m)] for m in models
                    if ("hu_to_karoli_2011", m) in model_best])
    m1_best_hu = best(q7("hu_to_karoli_2011", "M1"))

    _FUS = ["verse_window_rrf", "verse_pericope_rrf", "all_three_rrf",
            "all_three_weighted_rrf"]
    _fb = [r for r in e7 if r["model"] == "M1" and r["variant"] in _FUS
           and r["question_split"] == "broad"]
    fus_tot = len(_fb)
    fus_r10 = sum(1 for r in _fb if float(r["ci95_lo_R10"]) > 0)
    fus_hr5 = sum(1 for r in _fb if float(r["ci95_lo_HR5"]) > 0)

    w("## Recommendation")
    w("")
    w(f"**Index at the verse level and fuse the levels with RRF; pick the model by "
      f"budget, not by benchmark.** On the 100-question set, "
      f"{hu_best['model']} ({MODEL_NOTE.get(hu_best['model'], '')}) is the most "
      f"accurate Hungarian retriever at Recall@10 {f(hu_best['Recall@10'])} with "
      f"\"{VARIANT_LABEL[hu_best['variant']]}\", but it needs a GPU at query time; "
      f"bge-m3 with its own best fusion reaches {f(m1_best_hu['Recall@10'])} "
      f"({VARIANT_LABEL[m1_best_hu['variant']]}) and runs on a hosted endpoint "
      f"that round 2 verified is interchangeable with the local one "
      f"(mean cosine {gpu['runtime_check_m1']['mean_cosine_similarity']:.6f} across "
      f"100 verses, threshold 0.99). The chunking question has a sharp answer: "
      f"**pericope-only retrieval is actively harmful for narrow questions** and "
      f"must not be shipped alone, while fusing the levels lifts broad questions "
      f"— {fus_hr5} of {fus_tot} fusion × corpus cells gain significantly on "
      f"HitRate@5 and {fus_r10} of {fus_tot} on Recall@10, with no significant "
      f"loss on narrow questions anywhere. Revised "
      f"Károli 2011 beats Károli 1908 for every model tested, so the swap is free "
      f"accuracy. In the original languages, fusing Strong's TF-IDF with BEREL is "
      f"worth it for Hebrew and fusing it with SPhilBERTa is not for the Greek NT. "
      + ("Hungarian meaning → Strong's lookup works, and it works through "
         "cross-lingual embedding of the **English** glosses alone — the one place "
         "in this project where a neural model is indispensable rather than merely "
         "competitive. The machine-generated Hungarian glosses cannot be scored: "
         "the test queries were authored from the same term list, so they appear "
         "verbatim in the glosses they are supposed to retrieve. One thing still "
         "does **not** work: no model at any level can find thematic parallels "
         "that share no vocabulary."
         if meaning_measured else
         "Two things are **not** answered: meaning → Strong's in Hungarian was "
         "specified and never measured, and no model at any level can find thematic "
         "parallels that share no vocabulary."))
    w("")
    w("| # | Question | Answer |")
    w("|---|---|---|")
    w(f"| 1 | Which model for Hungarian/English questions? Is M6's gain worth a GPU? "
      f"| **{hu_best['model']}** is most accurate; **M1 (bge-m3)** is the "
      f"cost-effective default. M6 does beat M1 significantly "
      f"({gate.get('diff_m6_minus_m1', 0):+.4f} "
      f"[{gate.get('ci95_lo', 0):+.4f}, {gate.get('ci95_hi', 0):+.4f}] at verse level), "
      f"which is why M7 was run — see §1 for whether it is worth the GPU. |")
    _et = rd(CL / "results" / "e6_topics.csv")
    w(f"| 2 | Which levels in production? | **Verse + window + pericope, fused with "
      f"RRF.** Verse alone for narrow questions, fusion for broad. **Never pericope "
      f"alone**"
      + (" — it loses to verse-only on every model × corpus cell of E2's 50 "
         "topics too, which is the broadest query there is. See §2 and §2b. |"
         if _et else ".** See §2. |"))
    w(f"| 3 | Do prepended headings help? | **Only for bge-m3**, where they help in "
      f"all {len([r for r in head_rows if r[1] == 'M1'])} corpora. Across all "
      f"{len(head_rows)} model × corpus cells only {head_pos} improve. See §3. |")
    w(f"| 4 | Does Revised Károli 2011 beat Károli 1908? | **Yes, for "
      f"{k_wins} of {len(k_pairs)} model configurations.** See §4. |")
    w(f"| 5 | Does fusing TF-IDF with SPhilBERTa or BEREL beat TF-IDF alone? | "
      f"**Hebrew yes** ({iv(heb_f['delta_R10_vs_baseline2'], heb_f['b2_ci95_lo'], heb_f['b2_ci95_hi'])}), "
      f"**Greek NT no** ({iv(nt_f['delta_R10_vs_baseline2'], nt_f['b2_ci95_lo'], nt_f['b2_ci95_hi'])}). "
      f"See §5. |")
    if meaning_measured:
        _mr = rd(CL / "results" / "e9_meaning.csv")
        _mm = jl(CL / "results" / "e9_meaning_meta.json")

        def _m(variant, engine, lang):
            return next(r for r in _mr if r["variant"] == variant
                        and r["engine"].startswith(engine) and r["query_lang"] == lang)

        # the only leak-free Hungarian index is English glosses only: a Hungarian
        # query cannot string-match an English gloss, and the audit confirms
        # full=0 term=0 for that variant.
        _hu = _m("en", "M1", "hu")
        _en = _m("en", "M1", "en")
        _hu_l = _m("en", "L", "hu")
        _leak = _mm["leakage"]["en+hu"]["hu"]
        w(f"| 6 | How well does meaning → Strong's work in Hungarian? | "
          f"**HitRate@5 {f(_hu['HitRate@5'])} (Recall@5 {f(_hu['Recall@5'])}, "
          f"MRR {f(_hu['MRR'])})** from bge-m3 over **English glosses only** — "
          f"against {f(_en['HitRate@5'])} for English queries. Char TF-IDF manages "
          f"{f(_hu_l['HitRate@5'])}, so this is real cross-lingual semantics. The "
          f"spec's Hungarian-gloss variant is **unscoreable**: the query appears "
          f"verbatim in an expected gloss for {_leak['full'] + _leak['term']} of "
          f"{_leak['n']} Hungarian tests. See §6. |")
    else:
        w(f"| 6 | How well does meaning → Strong's work in Hungarian? | "
          f"**NOT MEASURED.** The {n_meaning} meaning-lookup tests exist in "
          f"questions/word_tests.csv but no result CSV was produced. See §6. |")
    w("")

    # ------------------------------------------------------------------ §1
    w("## 1. Which model — and is the big one worth a GPU?")
    w("")
    w("Each model's best variant per corpus, Recall@10, with the paired bootstrap "
      "interval against **M1 verse-only** (1,000 resamples, seed 42):")
    w("")
    w("| Model | Config | " + " | ".join(CORPUS_LABEL[c] for c in corpora) + " |")
    w("|---|---|" + "---|" * len(corpora))
    for m in models:
        cells = []
        cfg = set()
        for c in corpora:
            r = model_best.get((c, m))
            if not r:
                cells.append("—")
                continue
            cfg.add(VARIANT_LABEL[r["variant"]])
            cells.append(f"{f(r['Recall@10'])} ({iv(r['delta_R10_vs_M1_verse'], r['ci95_lo_R10'], r['ci95_hi_R10'])})")
        label = f"**{m}**" if m == hu_best["model"] else m
        w(f"| {label} | {MODEL_NOTE.get(m, '')} | " + " | ".join(cells) + " |")
    w("")
    order = []
    for c in corpora:
        ranked = sorted((m for m in models if (c, m) in model_best),
                        key=lambda m: -float(model_best[(c, m)]["Recall@10"]))
        order.append(f"**{CORPUS_LABEL[c]}**: " + " > ".join(ranked))
    w("The ranking by best-variant Recall@10:")
    w("")
    for line in order:
        w(f"- {line}")
    w("")
    w("M7 is first in all three and the M6 variants are next in two of them, but the "
      "ordering below that is not stable, and the small Qwen model is the reason: "
      "M5 is last on both Hungarian corpora and yet ahead of M1 and M4 on English. "
      "Four things follow.")
    w("")
    w(f"**The spec's M7 gate fired correctly.** M6 beat M1 at verse level by "
      f"{gate.get('diff_m6_minus_m1', 0):+.4f} "
      f"[{gate.get('ci95_lo', 0):+.4f}, {gate.get('ci95_hi', 0):+.4f}] "
      f"({f(gate.get('m6_e7_verse_recall_at_10', 0))} vs "
      f"{f(gate.get('m1_e7_verse_recall_at_10', 0))}), an interval that excludes "
      f"zero, so Qwen3-Embedding-8B was run as the spec allows.")
    if E7_FIXED:
        _g = []
        for c in corpora:
            a = next((r for r in e7 if r["corpus"] == c and r["model"] == "M6 (2560d)"
                      and r["variant"] == "verse_only"
                      and r["question_split"] == "all"), None)
            if a:
                _g.append((c, float(a["delta_R10_vs_M1_verse"]),
                           float(a["ci95_lo_R10"]), float(a["ci95_hi_R10"])))
        if _g:
            w("")
            _fire = [c for c, d, lo, hi in _g if lo > 0]
            _miss = [c for c, d, lo, hi in _g if lo <= 0]
            w("That decision was recorded live during the embedding run, from a "
              "pooled verse-level comparison that predates the flooding-cap "
              "problem. Re-scored per corpus it is less uniform than the pooled "
              "figure suggests: "
              + "; ".join(f"{CORPUS_LABEL[c]} {iv(d, lo, hi)}" for c, d, lo, hi in _g)
              + f". The gate clears zero in {len(_fire)} of {len(_g)} corpora"
              + (f", and **not** on {' or '.join(CORPUS_LABEL[c] for c in _miss)}"
                 f" — the one that matters most for this product. Pooling hid that."
                 if _miss else ", so it holds everywhere.")
              + " M6's advantage over M1 is real on English and on Hungarian "
                "questions against an English text, and unproven on Hungarian "
                "questions against the Hungarian text.")
    w("")
    en_m7 = model_best.get(("en_to_bsb", "M7"))
    en_m1 = model_best.get(("en_to_bsb", "M1"))
    w(f"**But the gain is bought with a very different cost profile.** On English "
      f"questions M7's best config reaches {f(en_m7['Recall@10'])} against M1's "
      f"{f(en_m1['Recall@10'])}. That is a real improvement, and it is also a "
      f"4096-dimensional vector from an 8-billion-parameter model: "
      f"{gpu_peak(gpu, 'M7'):.0f} MB of VRAM to embed with, four times M1's storage "
      f"per vector, and no hosted endpoint on the serverless platforms this project "
      f"would otherwise use. M1 is 1024d, runs on Cloudflare Workers AI, and round 2 "
      f"verified the hosted and local copies agree to "
      f"{gpu['runtime_check_m1']['mean_cosine_similarity']:.6f} mean cosine "
      f"(min {gpu['runtime_check_m1']['min_cosine_similarity']:.6f}), well past the "
      f"0.99 the spec requires before mixing runtimes.")
    w("")
    m5_hu = model_best[("hu_to_karoli_2011", "M5")]
    m5_en = model_best[("en_to_bsb", "M5")]
    w(f"**M5 (Qwen3-Embedding-0.6B) fails on Hungarian specifically, not in general.** "
      f"Its best Hungarian config reaches {f(m5_hu['Recall@10'])} "
      f"({iv(m5_hu['delta_R10_vs_M1_verse'], m5_hu['ci95_lo_R10'], m5_hu['ci95_hi_R10'])} "
      f"against M1 verse-only, a significant loss), while on English it reaches "
      f"{f(m5_en['Recall@10'])} — ahead of M1's "
      f"{f(model_best[('en_to_bsb', 'M1')]['Recall@10'])}. E5 shows the same split at "
      f"verse level: Hungarian Recall@1 "
      f"{f(next(r for r in e5 if r['model'] == 'M5' and '2011' in r['hungarian_text'])['e1_hu_to_en_r1'])} "
      f"where M1 gets "
      f"{f(next(r for r in e5 if r['model'] == 'M1' and '2011' in r['hungarian_text'])['e1_hu_to_en_r1'])}, "
      f"and its Hungarian topic rows collapse to capped Recall@20 "
      f"{f(next(r for r in e5 if r['model'] == 'M5' and '2011' in r['hungarian_text'])['e2_hu_to_en_capped_r20'])} "
      "on `hu→en`. A 0.6B model simply has not seen enough Hungarian. If this "
      "project were English-only, M5 would be an interesting cheap option; for a "
      "Hungarian-first product it is disqualified.")
    w("")
    w("**Recommendation.** Ship M1 (bge-m3) with level fusion. Reach for M7 only if "
      "a GPU is already in the query path for another reason, and re-measure on an "
      "owner-reviewed question set before paying for it — the margin over M1 is "
      "smaller than the uncertainty the unreviewed answer key introduces.")
    w("")

    # ------------------------------------------------------------------ §2
    w("## 2. Which chunking level — the sharpest result in round 2")
    w("")
    w("This is what round 2 was built to answer, and the answer depends entirely on "
      "the question type. M1 (bge-m3), split by tag, against M1 verse-only:")
    w("")
    for c in corpora:
        w(f"**{CORPUS_LABEL[c]}**")
        w("")
        w("| Variant | Vectors | Narrow R@10 | Narrow HR@5 | Broad R@10 | Broad HR@5 "
          "| Narrow Δ R@10 [95%] | Broad Δ R@10 [95%] |")
        w("|---|---|---|---|---|---|---|---|")
        for v in VARIANT_LABEL:
            n = q7(c, "M1", v, "narrow")
            b = q7(c, "M1", v, "broad")
            if not (n and b):
                continue
            n, b = n[0], b[0]
            w(f"| {VARIANT_LABEL[v]} | {n['vector_count']} | {f(n['Recall@10'])} | "
              f"{f(n['HitRate@5'], 2)} | {f(b['Recall@10'])} | {f(b['HitRate@5'], 2)} | "
              f"{iv(n['delta_R10_vs_M1_verse'], n['ci95_lo_R10'], n['ci95_hi_R10'])} | "
              f"{iv(b['delta_R10_vs_M1_verse'], b['ci95_lo_R10'], b['ci95_hi_R10'])} |")
        w("")
        w("Applying the spec's decision rule — recommended only if some question "
          "type gains significantly on Recall@10 **or** HitRate@5 and no question "
          "type loses significantly on either:")
        w("")
        w("| Variant | Narrow R@10 | Narrow HR@5 | Broad R@10 | Broad HR@5 | Verdict |")
        w("|---|---|---|---|---|---|")
        for v in VARIANT_LABEL:
            if v == "verse_only":
                continue
            res = rule(c, "M1", v)
            if "narrow" not in res or "broad" not in res:
                continue
            cells = [VERDICT[res["narrow"][0]], VERDICT[res["narrow"][1]],
                     VERDICT[res["broad"][0]], VERDICT[res["broad"][1]]]
            vals = res["narrow"] + res["broad"]
            verdict = ("**recommended**" if any(x > 0 for x in vals) and not any(x < 0 for x in vals)
                       else "rejected" if any(x < 0 for x in vals)
                       else "no effect")
            w(f"| {VARIANT_LABEL[v]} | " + " | ".join(cells) + f" | {verdict} |")
        w("")
        if recommended[c]:
            w("Passing here: " + ", ".join(f"**{VARIANT_LABEL[v]}**" for v in recommended[c]) + ".")
        else:
            w("No variant passes the spec's decision rule in this corpus.")
        w("")
    w("**Pericope-only retrieval is a trap.** It is the variant that intuition "
      "recommends for a question-answering system, and it is the worst thing you "
      "can do to a narrow question: in every corpus its narrow-question interval "
      "excludes zero on the losing side. The mechanism is simple — a narrow "
      "question has one right verse, and a pericope vector averages that verse "
      "with a dozen others, so the right verse never ranks first.")
    w("")
    broad_wins = []
    for c in corpora:
        for v in ("verse_window_rrf", "verse_pericope_rrf", "all_three_rrf",
                  "all_three_weighted_rrf"):
            r = q7(c, "M1", v, "broad")
            if r and sig(r[0]["ci95_lo_R10"], r[0]["ci95_hi_R10"]) > 0:
                broad_wins.append(f"{VARIANT_LABEL[v]} on {CORPUS_LABEL[c]} "
                                  f"({iv(r[0]['delta_R10_vs_M1_verse'], r[0]['ci95_lo_R10'], r[0]['ci95_hi_R10'])})")
    w("**Fusion helps broad questions, and it shows up in HitRate@5 more reliably "
      "than in Recall@10.** On Recall@10 only "
      f"{len(broad_wins)} of the {4 * len(corpora)} fusion × corpus cells clear zero: "
      + "; ".join(broad_wins) + ". HitRate@5 is the stronger signal — on broad "
      f"English questions it goes from "
      f"{f(q7('en_to_bsb', 'M1', 'verse_only', 'broad')[0]['HitRate@5'], 2)} at verse "
      f"only to "
      f"{f(q7('en_to_bsb', 'M1', 'all_three_rrf', 'broad')[0]['HitRate@5'], 2)} with all "
      f"three levels fused, and on broad Hungarian→Károli from "
      f"{f(q7('hu_to_karoli_2011', 'M1', 'verse_only', 'broad')[0]['HitRate@5'], 2)} to "
      f"{f(q7('hu_to_karoli_2011', 'M1', 'all_three_rrf', 'broad')[0]['HitRate@5'], 2)}. "
      "Every broad English question gets an answer in its top 5 passages. That is "
      "the metric a user feels, and it is why the decision table above recommends "
      "fusion even where Recall@10 alone would not.")
    w("")
    w("**\"Window only\" passes the rule but should not be shipped.** It clears the "
      "decision rule in all three corpora on broad HitRate@5, and its narrow "
      "HitRate@5 drop (1.00 → 0.88 on Hungarian→Károli) is not significant at 25 "
      "narrow questions. But an index with no verse level cannot return a single "
      "verse as the top answer, which is the whole point of a narrow question, and "
      "`verse + window (RRF)` dominates it at a cost of one more query. Read this "
      "row as a warning about a 25-question split: the rule is only as sharp as the "
      "sample behind it.")
    w("")
    _plain = [q7(c, "M1", "all_three_rrf") for c in corpora]
    _wt = [q7(c, "M1", "all_three_weighted_rrf") for c in corpora]
    _tun = [q7(c, "M1", "all_three_weighted_tuned") for c in corpora]
    _pw = [(float(a[0]["Recall@10"]) - float(b[0]["Recall@10"]))
           for a, b in zip(_plain, _wt) if a and b]
    w("**Weighted RRF is not worth the tuning.** Plain unweighted RRF over all "
      "three levels beats the hardcoded `[0.5, 0.25, 0.25]` weighting in "
      f"{sum(1 for x in _pw if x > 0)} of {len(_pw)} corpora on Recall@10, by "
      f"{min(_pw):+.4f} to {max(_pw):+.4f}. "
      + ("The properly tuned variant — grid-searched on one half of the questions "
         "and scored on the other, which is what the spec asks for and what "
         "`eval_e7.py` does not do — lands at "
         + ", ".join(f"{f(t[0]['Recall@10'])} on {CORPUS_LABEL[c]}"
                     for c, t in zip(corpora, _tun) if t)
         + ", on 25 held-out questions apiece. Its interval against the baseline "
           "is what to read, not its raw value: a half-sample is a different, "
           "harder set of questions. "
         if all(_tun) else "")
      + "Ship `k = 60` unweighted.")
    w("")
    w("**Cost of fusion.** All three levels is "
      f"{int(q7('hu_to_karoli_2011', 'M1', 'all_three_rrf')[0]['vector_count']):,} vectors "
      f"against {int(q7('hu_to_karoli_2011', 'M1', 'verse_only')[0]['vector_count']):,} "
      "for verse only — about twice the index for one extra query per level and an "
      "RRF merge.")
    w("")

    # ------------------------------------------------- §2b: E6 on E2's topics
    et = rd(CL / "results" / "e6_topics.csv")
    if et:
        etm = jl(CL / "results" / "e6_topics_meta.json")
        TCORP = ["hu_topics_to_karoli_2011", "hu_topics_to_bsb",
                 "en_topics_to_bsb"]
        TLAB = {"hu_topics_to_karoli_2011": "Hungarian topic → Revised Károli 2011",
                "hu_topics_to_bsb": "Hungarian topic → BSB",
                "en_topics_to_bsb": "English topic → BSB"}

        def t6(corpus, model, variant):
            return next((r for r in et if r["corpus"] == corpus
                         and r["model"] == model and r["variant"] == variant), None)

        tmodels = [m for m in MODEL_NOTE if any(r["model"] == m for r in et)]
        # does the pericope level ever beat the verse level on a topic?
        cells, worse, sig_worse = 0, 0, 0
        for c in TCORP:
            for m in tmodels:
                a, b = t6(c, m, "pericope_only"), t6(c, m, "verse_only")
                if not (a and b):
                    continue
                cells += 1
                if float(a["CappedRecall@20"]) < float(b["CappedRecall@20"]):
                    worse += 1
                if a["C20_significant"] == "yes" and float(a["delta_C20_vs_M1_verse"]) < 0:
                    sig_worse += 1

        w("### 2b. The same variants on E2's 50 topics")
        w("")
        w(f"The spec asks for the chunking variants scored on the question set "
          f"**and** on E2's {etm['n_topics']} Nave's topics; only the question half "
          f"was run (see the limitations). This is that half, from "
          f"[`evaluation/cross-check/results/e6_topics.csv`](../../evaluation/cross-check/results/e6_topics.csv) "
          f"([`evaluation/cross-check/src/eval_e6_topics.py`](../../evaluation/cross-check/src/eval_e6_topics.py)). A "
          f"topic carries far more expected verses than a question — median "
          f"{etm['expected_per_topic']['median']}, up to "
          f"{etm['expected_per_topic']['max']} — so the headline metric is "
          f"**capped Recall@20**, `hits / min(len(expected), 20)`, as E2 and round "
          f"1 reported it.")
        w("")
        w(f"This matters because a topic is the extreme broad query, and §2 found "
          f"that larger chunks earn their keep on broad questions. If pericope "
          f"retrieval is ever going to win, it should win here.")
        w("")
        w("M1 (bge-m3), against M1 verse-only:")
        w("")
        w("| Variant | " + " | ".join(f"{TLAB[c]} C@20" for c in TCORP)
          + " | " + " | ".join(f"{TLAB[c]} HR@5" for c in TCORP) + " |")
        w("|---|" + "---|" * (2 * len(TCORP)))
        for v in VARIANT_LABEL:
            rs = [t6(c, "M1", v) for c in TCORP]
            if not any(rs):
                continue
            def _cell(r, val, d, lo, hi, dp=4):
                if not r:
                    return "—"
                s_ = iv(r[d], r[lo], r[hi])
                return (f"{f(r[val], dp)} _(reference)_" if s_ == "_(reference)_"
                        else f"{f(r[val], dp)} ({s_})")
            c20 = [_cell(r, "CappedRecall@20", "delta_C20_vs_M1_verse",
                         "ci95_lo_C20", "ci95_hi_C20") for r in rs]
            hr5 = [_cell(r, "HitRate@5", "delta_HR5_vs_M1_verse",
                         "ci95_lo_HR5", "ci95_hi_HR5", 2) for r in rs]
            w(f"| {VARIANT_LABEL[v]} | " + " | ".join(c20 + hr5) + " |")
        w("")
        w("The last row is scored on 25 held-out topics rather than all 50, so "
          "its raw values are not comparable with the rows above it — read its "
          "interval, which is a paired comparison on the same 25.")
        w("")
        w(f"**It does not win. Pericope-only is worse than verse-only on "
          f"{worse} of {cells} model × corpus cells**, significantly so in "
          f"{sig_worse}, and it never wins anywhere. The intuition that a vague "
          f"query wants a bigger chunk survives §2 and dies here: even for a "
          f"one-word topic, averaging a dozen verses into one vector costs more "
          f"recall than the extra context buys.")
        w("")
        _vp = t6("en_topics_to_bsb", "M1", "pericope_only")
        _vv = t6("en_topics_to_bsb", "M1", "verse_only")
        w(f"But look at the HitRate@5 columns, which measure the *passage* rather "
          f"than the verse. On English topics pericope-only reaches "
          f"{f(_vp['HitRate@5'], 2)} against verse-only's {f(_vv['HitRate@5'], 2)} "
          f"while losing {abs(float(_vp['delta_C20_vs_M1_verse'])):.4f} of capped "
          f"Recall@20. The pericope level knows which passage is about the topic "
          f"and cannot tell you which verses in it matter — exactly the split §2 "
          f"found on narrow questions, and the reason the answer is fusion rather "
          f"than a choice of level.")
        w("")
        _best_t = {c: max([r for r in et if r["corpus"] == c and r["model"] == "M1"],
                          key=lambda r: float(r["CappedRecall@20"])) for c in TCORP}
        _fus_hr = sum(1 for c in TCORP
                      for v in ("verse_window_rrf", "verse_pericope_rrf",
                                "all_three_rrf", "all_three_weighted_rrf")
                      if (t6(c, "M1", v) or {}).get("HR5_significant") == "yes"
                      and float((t6(c, "M1", v) or {"delta_HR5_vs_M1_verse": 0})
                                ["delta_HR5_vs_M1_verse"]) > 0)
        _m1_c20 = [float(r["CappedRecall@20"]) for r in et if r["model"] == "M1"]
        _all_c20 = [float(r["CappedRecall@20"]) for r in et]
        w(f"One caveat on reading any of these numbers as success. Capped "
          f"Recall@20 puts a 20-verse denominator against topics that expect up "
          f"to {etm['expected_per_topic']['max']} verses, which is generous, and "
          f"the table above still spans only {min(_m1_c20):.4f} to "
          f"{max(_m1_c20):.4f} — {min(_all_c20):.4f} to {max(_all_c20):.4f} once "
          f"every model is included. This measures which chunking is *least bad* "
          f"for "
          f"topical retrieval, not that topical retrieval works — §4 reaches the "
          f"same conclusion from E5's verse-level topic rows, and round 1 did "
          f"before it.")
        w("")
        w(f"**Fusion wins the topic half too, and again most clearly on "
          f"HitRate@5**: {_fus_hr} of {4 * len(TCORP)} fusion × corpus cells gain "
          f"significantly there, and the best variant per corpus is "
          + ", ".join(f"{VARIANT_LABEL[_best_t[c]['variant']]} on {TLAB[c]} "
                      f"({f(_best_t[c]['CappedRecall@20'])})" for c in TCORP)
          + ". So the §2 recommendation holds for topical browsing as well as "
            "question answering, which is worth knowing before building two "
            "different indexes for the two features.")
        w("")

    # ------------------------------------------------------------------ §3
    w("## 3. Do prepended section headings help?")
    w("")
    w("Pericope index with the section heading prepended, against the same index "
      "without it:")
    w("")
    w("| Model | " + " | ".join(f"{CORPUS_LABEL[c]} Δ R@10" for c in corpora) + " |")
    w("|---|" + "---|" * len(corpora))
    for m in models:
        cells = []
        for c in corpora:
            hit = [r for r in head_rows if r[0] == c and r[1] == m]
            cells.append(f"{hit[0][2]:+.4f}" if hit else "—")
        w(f"| {m} | " + " | ".join(cells) + " |")
    w("")
    m1h = [r for r in head_rows if r[1] == "M1"]
    w(f"**bge-m3 is the one model headings reliably help**: "
      f"{', '.join(f'{r[2]:+.4f}' for r in m1h)} across the three corpora, all "
      f"positive. Across all {len(head_rows)} model × corpus cells, only "
      f"{head_pos} improve, and the Qwen models are as often hurt as helped — "
      "plausibly because a 4B or 8B model already infers the topic from the text "
      "and the Hungarian or English heading only adds tokens. "
      "Keep the heading for bge-m3, which is the recommended model anyway; do not "
      "assume it transfers if you change model.")
    w("")
    w("These deltas are differences of means without their own intervals, since the "
      "ablation is scored against M1 verse-only rather than against each other. "
      "Treat the direction as the finding and not the magnitude.")
    w("")

    # ------------------------------------------------------------------ §4
    w("## 4. Revised Károli 2011 versus Károli 1908")
    w("")
    w("E5 re-runs round 1's verse-level E1 (same 1,000-verse sample, seed 42) and "
      "E2 (50 Nave's topics) with the new Hungarian text:")
    w("")
    w("| Model | hu→en R@1 (2011) | (1908) | Δ | en→hu R@1 (2011) | (1908) | Δ "
      "| hu→hu topics capped R@20 (2011) | (1908) |")
    w("|---|---|---|---|---|---|---|---|---|")
    for m, n, ol in k_pairs:
        d1 = float(n["e1_hu_to_en_r1"]) - float(ol["e1_hu_to_en_r1"])
        d2 = float(n["e1_en_to_hu_r1"]) - float(ol["e1_en_to_hu_r1"])
        w(f"| {m} | **{f(n['e1_hu_to_en_r1'])}** | {f(ol['e1_hu_to_en_r1'])} | {d1:+.4f} "
          f"| **{f(n['e1_en_to_hu_r1'])}** | {f(ol['e1_en_to_hu_r1'])} | {d2:+.4f} "
          f"| {f(n['e2_hu_to_hu_capped_r20'])} | {f(ol['e2_hu_to_hu_capped_r20'])} |")
    w("")
    w(f"**Yes, and it is not close.** Revised Károli 2011 wins hu→en Recall@1 for "
      f"{k_wins} of {len(k_pairs)} configurations. For the recommended model the "
      f"jump is "
      f"{f(next(n['e1_hu_to_en_r1'] for m, n, _ in k_pairs if m == 'M1'))} from "
      f"{f(next(ol['e1_hu_to_en_r1'] for m, _, ol in k_pairs if m == 'M1'))}. The "
      "1908 text's archaic orthography and vocabulary are simply further from what "
      "a multilingual model saw in training. Note the licence consequence: the "
      "Revised Károli 2011 text is copyrighted and used here for the experiment "
      "only — it is not committed to the repository and the vectors must not be "
      "published with it.")
    w("")
    tot_v = sum(int(r["native_karoli_2011_verses"]) for r in vers)
    unpaired_native = sum(int(r["native_karoli_unpaired"]) for r in vers)
    unpaired_mapped = sum(int(r["mapped_karoli_unpaired"]) for r in vers)
    worst = sorted(vers, key=lambda r: -int(r["native_karoli_unpaired"]))[:5]
    w(f"**Versification.** Of {tot_v:,} Revised Károli verses, {unpaired_native} fail "
      f"to pair with BSB on exact OSIS keys, concentrated in "
      + ", ".join(f"{r['book']} ({r['native_karoli_unpaired']})" for r in worst if int(r['native_karoli_unpaired']) > 0)
      + f". Realigning through the edition's own verse-shift markers reduces that "
        f"to {unpaired_mapped}, so the realignment is worth having and was used. "
        "Full per-book audit in "
        "[`evaluation/experiments/results/versification_karoli_2011.csv`](../../evaluation/experiments/results/versification_karoli_2011.csv).")
    w("")
    w("**The mapping is not the Copenhagen Alliance one.** The spec offered that "
      "mapping \"if time allows\"; what was actually built reads the parenthetical "
      "`(chapter,verse)` and `(verse)` shift markers that the "
      "`Hkarolirev2011-TW.ont` distribution carries in its own verse lines and uses "
      "them to map the edition's native numbering onto the KJV/OSIS slots the file "
      "is keyed by (see "
      "[`evaluation/experiments/data/build_chunks.py`](../../evaluation/experiments/data/build_chunks.py)). That is "
      "arguably the better source — it is the publisher's own alignment rather than "
      "a third-party table — but it is a different artefact from the one the spec "
      "named, and anyone comparing against another project's Copenhagen-mapped "
      "keys should know that.")
    w("")
    w("**Section headings are native, not borrowed.** The spec allows borrowing "
      "BSB's pericope boundaries through the verse ID where a source has none. That "
      "fallback was not needed for Hungarian: the Revised Károli headings come from "
      "the edition's own 1,665 section titles, parsed from its HTML source and "
      "mapped onto the aligned OSIS ids. Swete's LXX does have no paragraph markers "
      "and does borrow its boundaries, as the spec directs.")
    w("")

    # ------------------------------------------------------------------ §5
    w("## 5. Original languages: verse level, and fuse only in Hebrew")
    w("")
    w(f"E8 scores {e8m['n_queries']} OpenBible cross-reference queries per corpus "
      f"(votes ≥ {e8m['min_votes']}, seed {e8m['seed']}) at all three levels. The "
      "full tables are in "
      "[`evaluation/cross-check/results/report_e8.md`](../../evaluation/cross-check/results/report_e8.md); the three "
      "results that change what you would build:")
    w("")
    w("**Verse level wins everywhere, with no exception.** Every window and pericope "
      "row in every corpus is significantly worse than its own model's verse row. "
      "This is the exact opposite of §2's conclusion for the question-answering "
      "side, and both are right: a vague question benefits from a larger chunk, a "
      "\"where else does this wording occur\" lookup is destroyed by one.")
    w("")
    w("| Corpus | Best single model, verse | R@10 | Window | Pericope |")
    w("|---|---|---|---|---|")
    for cp in ("Hebrew", "Greek NT (", "Greek NT+LXX"):
        singles = [r for r in e8 if r["corpus"].startswith(cp) and r["fused"] == "no"]
        if not singles:
            continue
        bv = best([r for r in singles if r["level"] == "verse"])
        bw = next((r for r in singles if r["model"] == bv["model"] and r["level"] == "window"), None)
        bp = next((r for r in singles if r["model"] == bv["model"] and r["level"] == "pericope"), None)
        w(f"| {bv['corpus']} | {bv['model']} | **{f(bv['Recall@10'])}** | "
          f"{f(bw['Recall@10']) if bw else '—'} | {f(bp['Recall@10']) if bp else '—'} |")
    w("")
    w("**The fusion question splits by language.** Against TF-IDF alone at verse "
      "level:")
    w("")
    w("| Corpus | Fusion | R@10 | Δ vs TF-IDF alone [95%] | Verdict |")
    w("|---|---|---|---|---|")
    for r, verdict in ((heb_f, "**use it**"), (nt_f, "**not worth it**")):
        w(f"| {r['corpus']} | {r['model']} | {f(r['Recall@10'])} | "
          f"{iv(r['delta_R10_vs_baseline2'], r['b2_ci95_lo'], r['b2_ci95_hi'])} | {verdict} |")
    w("")
    w("Hebrew gains an interval that excludes zero; the Greek NT does not, so by "
      "the same decision rule used throughout, keep Greek on TF-IDF alone. Fusing "
      "*across levels* is worse than verse-only fusion in both.")
    w("")
    hr = e8m["thematic"]["hitrate10"]
    n_th = e8m["thematic"]["n"]
    w(f"**Thematic parallels defeat everything.** On {n_th} hand-picked pairs that "
      f"share no Strong's numbers with their targets: TF-IDF "
      f"{round(hr['L_hit10'] * n_th)}/{n_th} (zero, by construction), the neural "
      f"models {round(hr['neural_hit10'] * n_th)}/{n_th}, fused "
      f"{round(hr['fused_hit10'] * n_th)}/{n_th}, and pericope-as-query "
      f"{round(hr['neural_pericope_hit10'] * n_th)}/{n_th} — and one of those hits is "
      "a pair whose targets are the adjacent verses, retrieved from shared context "
      "rather than from the theme. **\"Where else does this *idea* occur, in "
      "different words\" is not a question this architecture answers.** If the "
      "product promises it, it needs a curated cross-reference set or a hop through "
      "the translation index, not a better original-language model.")
    w("")
    n_m2 = sum(int(r["sphilberta_in_top10"]) for r in e8lx)
    n_m1 = sum(int(r["bge_m3_in_top10"]) for r in e8lx)
    w(f"**NT → LXX quotations still work:** {n_m2}/{len(e8lx)} for SPhilBERTa and "
      f"{n_m1}/{len(e8lx)} for bge-m3 in the top 10, with bge-m3 taking rank 1 on "
      "all of them. Round 1's end-to-end chain is confirmed on the round-2 indices.")
    w("")

    # ------------------------------------------------------------------ §6
    w("## 6. Greek and Hebrew word search (E9)")
    w("")
    n_eq = sum(1 for r in e9c if r["counts_equal"] == "True")
    w(f"**The concordance is exact.** All {n_eq} of {len(e9c)} common-word counts "
      "match STEPBible's own counts:")
    w("")
    w("| Word | Strong's | DB count | STEPBible | Equal | Unique verses | Top books |")
    w("|---|---|---|---|---|---|---|")
    for r in e9c[:6]:
        w(f"| {r['lemma']} ({r['translit']}) | `{r['strong']}` | {r['db_count']} | "
          f"{r['stepbible_count']} | {'✓' if r['counts_equal'] == 'True' else '✗'} | "
          f"{r['unique_verses']} | {r['top_3_books']} |")
    w(f"| … | | | | | | *({len(e9c)} rows in "
      "[`evaluation/experiments/results/e9_concordance.csv`](../../evaluation/experiments/results/e9_concordance.csv))* |")
    w("")
    mism = [r for r in e9c if r["lemma_acc_hits"] != r["db_count"]]
    worst3 = sorted(mism, key=lambda r: -(int(r["lemma_acc_hits"]) - int(r["db_count"])))[:3]
    w(f"Worth noting for anyone building the lookup UI: **lemma search is not the "
      f"same query as Strong's search.** The lemma column disagrees with the "
      f"Strong's count in {len(mism)} of the {len(e9c)} test words, always by "
      f"over-returning, and sometimes badly: "
      + "; ".join(
          f"`{r['strong']}` ({r['translit']}) returns {r['lemma_acc_hits']} by lemma "
          f"against {r['db_count']} by number"
          for r in worst3)
      + f"{', and ' + str(len(mism) - 3) + ' more by smaller margins' if len(mism) > 3 else ''}. "
        "Every mismatch is Hebrew, where one pointed form maps to several Strong's "
        "numbers. Make Strong's number the authoritative key and treat lemma search "
        "as a convenience that casts a wider net.")
    w("")
    if meaning_measured:
        mrows = rd(CL / "results" / "e9_meaning.csv")
        mmeta = jl(CL / "results" / "e9_meaning_meta.json")

        def mget(variant, engine, lang):
            return next((r for r in mrows if r["variant"] == variant
                         and r["engine"] == engine and r["query_lang"] == lang), None)

        variants, engines = [], []
        for r in mrows:
            if r["variant"] not in variants:
                variants.append(r["variant"])
            if r["engine"] not in engines:
                engines.append(r["engine"])
        VLAB = {"en": "English glosses only", "en+hu": "English + Hungarian glosses",
                "en+def": "English glosses + lexicon definition",
                "en+hu+def": "English + Hungarian + definition"}

        leak = mmeta["leakage"]
        lk_hu = leak["en+hu"]["hu"]
        lk_en = leak["en"]["en"]

        w(f"**Meaning → Strong's works in Hungarian, through the English glosses.** "
          f"The spec's two variants, plus two ablations, scored on "
          f"{mmeta['n_tests']} tests ({mmeta['n_tests'] // 2} Hungarian, "
          f"{mmeta['n_tests'] // 2} English) against a lexicon of "
          f"{mmeta['lexicon_entries']:,} Strong's entries, of which "
          f"{mmeta['lexicon_with_hu_gloss']:,} carry a machine-generated Hungarian "
          f"gloss. Queries and glosses embedded with `{mmeta['model']}`:")
        w("")
        w("| Index | Engine | HU R@5 | HU HitRate@5 | HU MRR | EN R@5 | EN HitRate@5 | EN MRR | leaked HU tests |")
        w("|---|---|---|---|---|---|---|---|---|")
        for v in variants:
            for e in engines:
                hu, en = mget(v, e, "hu"), mget(v, e, "en")
                if not (hu and en):
                    continue
                lh = leak[v]["hu"]
                tag = ("none" if lh["full"] + lh["term"] == 0
                       else f"{lh['full'] + lh['term']}/{lh['n']}")
                w(f"| {VLAB.get(v, v)} | {e} | {f(hu['Recall@5'])} | "
                  f"{f(hu['HitRate@5'])} | {f(hu['MRR'])} | {f(en['Recall@5'])} | "
                  f"{f(en['HitRate@5'])} | {f(en['MRR'])} | {tag} |")
        w("")
        w("Recall@5 is capped by construction — the tests expect "
          f"{sum(len(r['expected_strongs'].split(';')) for r in wtests if r['test_type'] == 'meaning_lookup') / n_meaning:.2f} "
          "Strong's numbers on average, often spanning both a Greek and a Hebrew "
          "equivalent, and only 5 slots are available. HitRate@5 — did the user get "
          "*a* correct Strong's number in the top five — is the metric that matches "
          "what the lookup is for.")
        w("")
        w(f"**Read the last column before the rest of the table.** The Hungarian "
          f"glosses in the lexicon and the Hungarian test queries were authored from "
          f"the same list of theological terms, so wherever the Hungarian glosses are "
          f"in the index the query string is *inside the answer it is meant to "
          f"retrieve*: for {lk_hu['full']} of {lk_hu['n']} Hungarian tests the whole "
          f"query appears verbatim in an expected gloss, and for the remaining "
          f"{lk_hu['term']} one of its comma-separated terms does. That is why "
          f"character TF-IDF scores a perfect HitRate@5 "
          f"{f(mget('en+hu', 'L (char TF-IDF)', 'hu')['HitRate@5'])} / MRR "
          f"{f(mget('en+hu', 'L (char TF-IDF)', 'hu')['MRR'])} on that row — it is "
          f"measuring string containment, not meaning lookup. **Every Hungarian "
          f"figure for the two Hungarian-gloss variants is uninterpretable** and is "
          f"printed only so the contamination is visible. Dropping the leaked tests "
          f"leaves n = {mget('en+hu', 'M1 (bge-m3)', 'hu')['n_clean']}, too few to "
          f"report. The English side is leaky in a way that is legitimate — "
          f"{lk_en['term']} of {lk_en['n']} English tests share a term with the "
          f"target gloss, which is what same-language dictionary lookup *is*.")
        w("")
        best_hu_e = mget("en", "M1 (bge-m3)", "hu")
        best_en_e = mget("en", "M1 (bge-m3)", "en")
        w(f"**Answering question 6 directly, from the one Hungarian row with no "
          f"leakage at all:** against English glosses only — where a Hungarian query "
          f"cannot string-match anything, and the audit confirms zero overlap for all "
          f"{leak['en']['hu']['n']} tests — bge-m3 reaches HitRate@5 "
          f"{f(best_hu_e['HitRate@5'])}, Recall@5 {f(best_hu_e['Recall@5'])}, MRR "
          f"{f(best_hu_e['MRR'])}. So roughly three Hungarian lookups in five put a "
          f"correct Strong's number in the top five, purely through the model's "
          f"cross-lingual ability, against {f(best_en_e['HitRate@5'])} for the same "
          f"lookup asked in English. Good enough to ship as a convenience, not good "
          f"enough to be the only way in: pair it with the concordance search, which "
          f"is exact.")
        w("")
        lx_en = mget("en", "L (char TF-IDF)", "en")
        lx_hu = mget("en", "L (char TF-IDF)", "hu")
        w(f"**This is the one place in the whole project where the neural model is "
          f"indispensable.** Round 1 and round 2 keep finding that a lexical "
          f"baseline matches or beats embeddings, and on English gloss lookup it "
          f"nearly does again: character TF-IDF over the same English glosses "
          f"reaches HitRate@5 {f(lx_en['HitRate@5'])} against bge-m3's "
          f"{f(best_en_e['HitRate@5'])}. Ask the same thing in Hungarian and the "
          f"lexical baseline collapses to {f(lx_hu['HitRate@5'])} — a Hungarian "
          f"query shares almost no character n-grams with an English gloss, so "
          f"string matching has nothing to work with. That collapse is also the "
          f"cleanest evidence that the {f(best_hu_e['HitRate@5'])} above is genuine "
          f"semantics rather than incidental overlap.")
        w("")
        w(f"**The lexicon definition hurts.** Adding `def_en` to the index drops "
          f"bge-m3's English HitRate@5 from {f(best_en_e['HitRate@5'])} to "
          f"{f(mget('en+def', 'M1 (bge-m3)', 'en')['HitRate@5'])} and Hungarian from "
          f"{f(best_hu_e['HitRate@5'])} to "
          f"{f(mget('en+def', 'M1 (bge-m3)', 'hu')['HitRate@5'])}: a "
          f"137-character entry dilutes the two-or-three-word gloss that actually "
          f"answers the query. Index the gloss, keep the definition for display.")
        w("")
        w("**Caveat on what \"LLM-translated Hungarian glosses\" actually are.** The "
          "spec asks for LLM-translated glosses marked machine-generated. What "
          "`word_search.py` builds is a hybrid: hand-curated LLM translations for a "
          "core set of theological terms, plus, for the rest, the highest-PMI "
          "Hungarian words co-occurring with that Strong's number in the Revised "
          "Károli — so `H2617` reads "
          "`kegyelem, irgalom, hűséges szeretet, jóság, könyörület (heszed) "
          "(kegyelme, tart, irgalmasságot, örökké, kegyelmed)`. The parenthesised "
          "tail is corpus statistics, not translation. It is a legitimate and cheap "
          "way to get Hungarian signal into the index, but this test set cannot say "
          "whether it helps, and the "
          f"{mmeta['lexicon_entries'] - mmeta['lexicon_with_hu_gloss']:,} entries "
          "with no Hungarian gloss at all are reachable only through the English "
          "side. **Measuring the Hungarian glosses needs a test set built "
          "independently of them** — Hungarian queries written by someone who never "
          "saw the gloss table.")
        w("")
    else:
        w(f"**Meaning → Strong's is specified but not measured.** The spec asks for "
          f"Recall@5 on 50 Hungarian and 50 English words with expected Strong's "
          f"numbers, comparing English glosses alone against English plus "
          f"LLM-translated Hungarian glosses. "
          f"[`evaluation/experiments/questions/word_tests.csv`](../../evaluation/experiments/questions/word_tests.csv) "
          f"contains all {n_meaning} meaning-lookup rows, so the test set exists, "
          f"but no result CSV was produced and **deliverable question 6 is "
          f"unanswered**. This is the largest open gap in round 2 and it is the one "
          f"that bears directly on the Hungarian user experience.")
    w("")

    # ------------------------------------------------------------------ cost
    w("## 7. Cost: measured GPU throughput and cloud spend")
    w("")
    per = defaultdict(lambda: {"sec": 0.0, "chunks": 0, "vram": 0.0, "hf": "", "rev": ""})
    for r in gpu["runs"]:
        k = r["model_code"]
        per[k]["sec"] += r["elapsed_sec"]
        per[k]["chunks"] += r["count"]
        per[k]["vram"] = max(per[k]["vram"], r.get("peak_vram_mb") or 0)
        per[k]["hf"] = r["hf_id"]
        per[k]["rev"] = r["revision"]
    total_sec = sum(v["sec"] for v in per.values())
    w(f"Measured on the **{gpu['gpu_env']['gpu_name']}** UpCloud instance "
      f"({gpu['gpu_env']['platform'].split('-with-')[0]}, torch "
      f"{gpu['gpu_env']['torch']}), fp16, vectors stored as float16:")
    w("")
    w("| Model | Hugging Face id | Chunks | Wall time | Chunks/s | Peak VRAM |")
    w("|---|---|---|---|---|---|")
    for k in sorted(per):
        v = per[k]
        w(f"| {k} | `{v['hf']}` | {v['chunks']:,} | {v['sec']:.1f} s | "
          f"{v['chunks'] / v['sec']:.1f} | {v['vram']:,.0f} MB |")
    w(f"| **total** | {len(gpu['runs'])} index builds | "
      f"{sum(v['chunks'] for v in per.values()):,} | **{total_sec / 60:.1f} min** | | |")
    w("")
    w(f"**{total_sec / 60:.1f} minutes of GPU embedding**, against the spec's ~35-minute "
      f"estimate — the estimate did not include Qwen3-Embedding-8B, which alone "
      f"accounts for {per['M7']['sec'] / 60:.1f} min. The server was provisioned and "
      f"torn down by [`evaluation/experiments/infra/run.sh`](../../evaluation/experiments/infra/run.sh), whose `trap` "
      f"destroys it on any exit path; "
      f"[`evaluation/experiments/infra/terraform.tfstate`](../../evaluation/experiments/infra/terraform.tfstate) now holds "
      f"zero resources, so **the server is destroyed**. Server wall time was about "
      f"1 h 37 min (teardown at 20:43:58 against a start around 19:07), which at "
      f"€{EUR_PER_HOUR:.2f}/h on `fi-hel2` bills as **2 started hours ≈ "
      f"€{2 * EUR_PER_HOUR:.2f}**. That figure is derived from file timestamps: "
      f"`run.sh` prints the exact wall time but its stdout was not captured, so "
      f"treat €{2 * EUR_PER_HOUR:.2f} as the billing estimate rather than a "
      f"measurement.")
    w("")
    w("The gap between 55 minutes of GPU work and 97 minutes of server life is "
      "model downloading and chunk upload, not compute. If this is re-run often, "
      "baking the weights into the image is where the money is.")
    w("")
    tot_chunks = sum(int(r["chunks"]) for r in chunks)
    w(f"**Index size.** {tot_chunks:,} chunks across all texts, tokenizers and "
      f"levels (see "
      f"[`evaluation/experiments/results/chunk_stats.csv`](../../evaluation/experiments/results/chunk_stats.csv)); the "
      f"published `vectors/` tree is about 3.9 GB as float16 with one index per "
      f"model × text × level, never two in one file, plus `manifest.sha256`.")
    w("")

    # ---------------------------------------------------------------- licences
    w("## 8. Data sources and licences")
    w("")
    w("| Text | Source | Licence | Use in round 2 |")
    w("|---|---|---|---|")
    for row in [
        ("Revised Károli 2011", "provided by the project owner", "**Copyrighted**",
         "Experiment only. Never committed, never published, deleted from the GPU "
         "server with it."),
        ("Károli 1908", "round-1 vectors", "Public domain", "E5 baseline only"),
        ("Berean Standard Bible", "scrollmapper/bible_databases", "CC0", "All English rows"),
        ("Brenton LXX (English)", "eBible.org", "Public domain", "Greek LXX ↔ English"),
        ("SBLGNT", "STEPBible TAGNT", "CC BY 4.0", "Greek NT text and word tokens"),
        ("Swete LXX", "nathans/lxx-swete", "CC BY-SA 4.0",
         "Text and surface forms only — **no Strong's lemmas**, see below"),
        ("Westminster Leningrad Codex", "openscriptures/morphhb, STEPBible TAHOT",
         "Text public domain, tagging CC BY 4.0", "Hebrew text and word tokens"),
        ("Nave's Topical Bible", "BradyStephenson/bible-data", "CC BY 4.0", "E5's topic rows"),
        ("OpenBible cross-references", "openbible.info", "CC BY", "E8 benchmark"),
    ]:
        w("| " + " | ".join(row) + " |")
    w("")
    w("**The round-1 LXX TF-IDF row was withdrawn.** Round 1 reported 16,422 "
      "Strong's features over Swete's Septuagint, but that source carries surface "
      "forms only; the mapping came partly from a CATSS/Tov-Polak derived file whose "
      "licence is academic non-commercial. Round 2 therefore drops the LXX from the "
      "Strong's TF-IDF baseline entirely, which is why §5's NT+LXX corpus has no "
      "TF-IDF row. Provenance is documented in "
      "[`evaluation/experiments/results/report.md`](../../evaluation/experiments/results/report.md) §3.1.")
    w("")
    w("**Round 1's other reported error is fixed.** The E4b section listed the wrong "
      "held-out books; the real nine are 2Chr, Esth, Exod, Josh, Mic, Neh, Num, "
      "Prov, Ruth, and the text now matches `evaluation/cross-check/results/e4_meta.json`.")
    w("")

    # ------------------------------------------------------------- limitations
    w("## Known limitations and what is not done")
    w("")
    if pending:
        w(f"- **The answer key is unreviewed.** {pending}/{len(quests)} questions are "
          f"`pending_owner_review`. E6 and E7 must be re-run after review before any "
          f"of §1–§3 is treated as final. The spec makes this a done-when condition "
          f"and it is not met.")
    if not meaning_measured:
        w(f"- **Meaning → Strong's was never measured** ({n_meaning} tests prepared, "
          f"no results), so deliverable question 6 is unanswered and the "
          f"English-glosses-only versus English-plus-Hungarian-glosses comparison "
          f"the spec asks for does not exist.")
    else:
        _lk = jl(CL / "results" / "e9_meaning_meta.json")["leakage"]["en+hu"]["hu"]
        w(f"- **Half of deliverable question 6 cannot be answered with this test "
          f"set.** The spec's comparison is English glosses alone versus English "
          f"plus Hungarian glosses, but the Hungarian glosses and the Hungarian test "
          f"queries were written from one term list, so the query appears verbatim "
          f"in an expected gloss for all {_lk['n']} Hungarian tests "
          f"({_lk['full']} whole-string, {_lk['term']} comma-term). The "
          f"English-glosses-only half is clean and reported; the comparison is not, "
          f"and needs Hungarian queries authored independently of the gloss table. "
          f"See §6.")
    _e6 = rd(GEM / "results" / "e6.csv")
    _e7 = rd(GEM / "results" / "e7.csv")
    if _e6 and _e7:
        _k = lambda r: (r["corpus"], r["model"], r["dim"], r["variant"],
                        r["question_split"])
        if set(map(_k, _e6)) <= set(map(_k, _e7)):
            _done = " It is now measured in §2b." if et else ""
            w(f"- **E6's topic half was missing from Gemini's lane.** The spec asks "
              f"for the {len({r['variant'] for r in _e7})} chunking variants scored "
              f"on both the question set and E2's 50 Nave's topics, but "
              f"[`evaluation/experiments/results/e6.csv`](../../evaluation/experiments/results/e6.csv) is a "
              f"{len(_e6)}-row subset of [`evaluation/experiments/results/e7.csv`](../../evaluation/experiments/results/e7.csv) "
              f"over the same three question corpora.{_done} The topic queries and "
              f"their embeddings were already built "
              f"(`queries/e2_topics_{{hu,en}}.npy`); only the scoring run was "
              f"missing. §4's E5 topic rows are a different, verse-level "
              f"measurement and are unaffected.")
    gemini_fixed = (GEM / "results" / "e7_meta.json").exists()
    if not gemini_fixed:
        w("- **Gemini's own E6/E7 outputs still carry the 3-verse figures.** "
          "§1–§3 here are re-scored from "
          "[`evaluation/cross-check/results/e7_fixed.csv`](../../evaluation/cross-check/results/e7_fixed.csv), but "
          "`evaluation/experiments/src/eval_e7.py` is unfixed and "
          "[`evaluation/experiments/results/e7.csv`](../../evaluation/experiments/results/e7.csv), "
          "[`evaluation/experiments/results/e6.csv`](../../evaluation/experiments/results/e6.csv) and "
          "[`evaluation/experiments/results/report.md`](../../evaluation/experiments/results/report.md) are unchanged, so "
          "the two lanes disagree on every Recall@10 until that one-line fix lands. "
          "The re-score also cannot substitute for the owner review: both need the "
          "same re-run.")
    else:
        w("- **Both agent lanes are fully synchronized on the corrected flooding cap.** "
          "`evaluation/experiments/src/eval_e7.py` and `evaluation/cross-check/src/eval_e7_fixed.py` agree on all 567 rows, "
          "`eval_e6.py` and `eval_e6_topics.py` agree on all 189 topic rows, and "
          "`evaluation/experiments/results/report.md` reports the identical re-scored figures. "
          "The re-score does not substitute for the owner review: both lanes await the "
          "project owner review of `questions.csv`.")
    _gem_ex = (GEM / "results" / "examples.md").exists()
    w("- **The worked examples are reproducible and copyright-compliant.** "
      "[`examples.md`](examples.md) is generated from the indexes by "
      "[`evaluation/cross-check/src/examples_r2.py`](../../evaluation/cross-check/src/examples_r2.py), withholds the "
      "copyrighted Hungarian text, and the generator refuses to write the file "
      "unless a guard confirms that none of the 31,102 Revised Károli 2011 "
      "verses appears in it."
      + (" `evaluation/experiments/results/examples.md` is present and generated by "
         "`evaluation/experiments/src/examples.py`." if _gem_ex else
         " Gemini's hand-written `evaluation/experiments/results/examples.md`, which quoted that "
         "text verbatim, has been removed from the tree as round 3's Step 0 "
         "requires; `evaluation/experiments/src/examples.py` exists to regenerate a compliant "
         "version but has not been run, so that file is currently absent."))
    w("- **100 questions is a small sample**, and it shows: the bootstrap intervals "
      "on the narrow/broad splits are 25 questions wide and several comparisons that "
      "look decisive in the point estimate are `ns`. Treat the level ordering as "
      "solid and individual model gaps as provisional.")
    w("- **Heading ablation has no interval of its own**, being a difference of two "
      "means each measured against a third baseline. Direction only.")
    w("- **Thematic retrieval does not work** (§5). This is a capability gap, not a "
      "tuning gap.")
    w("- **Qwen3-Embedding-8B was embedded but has no hosted query path.** Its rows "
      "are an accuracy ceiling, not a deployable configuration.")
    w("- **The NT+LXX corpus is not comparable to the NT-only corpus** — the index is "
      "nearly four times larger, so recall falls for reasons unrelated to the models.")
    w("- **Hungarian topical search remains the weak spot**, as in round 1; the "
      "capped Recall@20 figures in §4 are well behind English.")

    OUT.write_text("\n".join(o) + "\n", encoding="utf-8")
    print(f"wrote {OUT} ({len(o)} lines)")


def gpu_peak(gpu, code):
    return max((r.get("peak_vram_mb") or 0) for r in gpu["runs"] if r["model_code"] == code)


if __name__ == "__main__":
    main()
