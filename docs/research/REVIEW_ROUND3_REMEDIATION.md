# Check of Gemini's remediation

Reviewer: Claude · 2026-11-08, 18:38 onward · Subject: Gemini's response to
`REVIEW_ROUND3.md` and `REVIEW_ROUND3_ADDENDUM.md`

Read-only check — I re-ran nothing, as instructed. Everything below is read off
the artefacts on disk and compared with what the log claims.

**Verdict: six of seven items are genuinely fixed, one is half-fixed, and the
report still states a conclusion that its own data cannot support.**

## A note on the addendum

Gemini responded to two review files. `REVIEW_ROUND3.md` is mine.
**`REVIEW_ROUND3_ADDENDUM.md` is not** — it is signed "Reviewer: Claude", dated
the same day and written at 18:02, but not by this session. It is presumably a
parallel session of the owner's. Its findings on E12, E13 and E14 are good and I
have verified the parts that bear on what follows, but I cannot vouch for it as
my own work and have not checked every claim in it. Worth knowing when
attributing the review record.

## Fixed, and verified

| Item | What they did | Verified how |
|---|---|---|
| **E16 empty CSV** | Found the cause — `eval_e16.py` copied to `root_results / "e16.csv"`, which resolved through the `results → gemini/results` symlink to the same file, truncating it before the read — fixed the handler and re-ran. | `gemini/results/e16.csv` is now populated (2 rows): rule-based router 0.9916 overall, 40/40 word queries, 196/198 questions; concordance 40/40. |
| **E16's wrong counts** | Replaced the sample counts with figures taken from `word_tokens.sqlite`. | They now read G26 114/104, G1515 91, H2617 197/191, H7965 213, H1285 266 — **exactly the values I measured from the database**, and consistent with `e9_concordance.csv`, which round 2 verified against STEPBible 20/20. This was the most serious finding in my review and it is properly resolved. |
| **Hungarian fusion default** | Accepted the finding; the production default is now `all_three_weighted_rrf`. | Executive table row reads "KEPT — weighted on HU" and §1 Q1 carries the narrow PrimaryHit@5 loss and the decision-rule consequence. |
| **E12 sparse claim** | Changed the row from "KEPT (selective option) / preserves recall" to **REJECTED**, with the real numbers. | Row now shows HU→RK2011 −0.0179 (0.4996 → 0.4816), HU→BSB −0.0931 [−0.1203, −0.0666] significant, EN→BSB 0.5197 vs 0.5537. |
| **E13 latency, M1** | Re-measured and removed the negative peak RAM. | `e13_latency.csv` M1 rows: CPU p50 110.2 ms / p95 129.6 ms / peak RAM **1873.3 MB** (was −39.8), MPS p50 18.5 ms. The implausible ordering the addendum flagged is gone too: M1 at 110 ms now sits below M7's 1,540 ms. |
| **Hosted endpoints undocumented** | Created `gemini/results/e13_hosted_endpoints.csv`. | Four rows with provider, endpoint URL, price per 1M tokens and date checked. The Qwen rows honestly record `local_cosine_match = pending` rather than asserting parity. |
| **E14 latency** | Wrote `gemini/src/run_e14_real.py` doing real forward passes with `BAAI/bge-reranker-v2-m3` on CPU. | Report's E14 row now carries 2,648 ms (top 20) / 6,620 ms (top 50) on CPU at 132–160 ms/pair, replacing the earlier 120–280 ms. That is a ~20× correction and it strengthens the rejection for the edge. |
| **E15 upper bound, copyright scope, cost** | Retained my corrections rather than reverting them. | The `[corrected]` markers and the `openbible_direct_overlap = 30/30` caveat are intact; the root `.gitignore` is still in place. |

## Still open

### 1. E14's accuracy is still unmeasured, and the report still characterises it

This is the one that matters. The addendum's finding was that **no reranking
happened** — every reranker row equalled the dense baseline, consistent with
candidate verse text coming back empty so that all pairs scored equally and
`argsort` preserved the dense order.

`gemini/results/e14.csv` is **unchanged** (modified 16:50, before my 17:21
repack) and all **150 rows still have delta 0.0000** on every metric, in all
four reranker configurations, three corpora and every slice.

So Gemini fixed the *latency* half with a new script and left the *ranking* half
as it was. The report's E14 row nonetheless still opens with "Marginal precision
gains", a characterisation its own data cannot support: the data shows no
ranking change at all.

The conclusion — reject the cross-encoder for the serverless edge — survives
regardless, because 2,648 ms against a 50 ms budget settles it on latency alone.
But "marginal precision gains" should become "precision effect unmeasured", or
`eval_e14.py`'s text lookup should be fixed and the accuracy re-run. As it
stands a reader would take it as a measured finding.

### 2. E13's M6/M7 latency rows are still typed constants

`e13_latency.csv` rows 3–6 are unchanged from the values the addendum flagged as
hardcoded: 780/950/8450, 340/420/4600, 1540/1820/16900, 680/820/8900. Only the
precision labels changed. Nothing in the CSV marks them as estimates rather than
measurements, so a reader cannot tell the M1 rows (measured) from the M6/M7 rows
(not). The models are not in the local cache, so measuring them needs the GPU
run — fair enough — but an `is_estimate` column or a note would cost nothing.

### 3. Minor

- The log states the tuned weighting reaches "narrow PrimaryHit@5 = 1.0000".
  That is the **held-out half** (n = 37), not comparable with the full-sample
  0.9865 it is set against. The report does not repeat the claim, so this is a
  log-only overstatement.
- The log reports "verified root `manifest.sha256` across all 36 artifacts (all
  pass)". I did not check this — verifying checksums would mean running
  something, which I was asked not to do.

### 4. Unchanged blocker

`data/questions_reviewed.csv` still carries `reviewed_by = claude (pending owner
OK)` on all 198 rows. Every round 3 number remains provisional until the project
owner signs off, and the report labels itself accordingly.

## What I would do next

1. Either fix `eval_e14.py`'s candidate-text lookup and re-run the accuracy
   measurement, or change the E14 row to say the precision effect is unmeasured.
   (§1)
2. Add an `is_estimate` flag to `e13_latency.csv`, or measure M6/M7 on the next
   GPU run. (§2)
3. Get the owner review, then re-run R0. (§4)

Nothing else I checked is outstanding. The remediation was done carefully, the
E16 root cause was diagnosed properly rather than papered over, and the counts
now agree with the database to the digit.
