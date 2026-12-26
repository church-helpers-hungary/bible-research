# Hungarian dictionary glosses — how to run

Goal and reasoning: `PLAN_hungarian_glosses.md`. This folder is the job itself.

| Step | Command | Where it runs |
|---|---|---|
| 1. Build evidence | `python3 pipeline/glosses/prepare_evidence.py` | locally, parsing only (already done once) |
| 2. Ask the model | route A or route B below | Google's servers |
| 3. Check, review, apply | `python3 pipeline/glosses/check_apply.py` (then `--apply`) | locally, no model |

What step 1 produced (`pipeline/glosses/work/`):

- `batches/pilot_0001.txt … pilot_0015.txt` — 300 words: 100 frequent, 100 middle, 100 that occur once; half Greek, half Hebrew.
- `batches/full_0001.txt … full_0621.txt` — all 12,416 words that need a model, 20 per file, most frequent first.
- `names.json` — 1,494 names taken straight from RK2011 (Dávid, Jeruzsálem); no model needed.
- `evidence.jsonl` — the same evidence in machine-readable form, used by step 3.

Always run the pilot first and have it reviewed before the full set.

## Route A — Gemini API with a key (standalone script)

Needs a `GEMINI_API_KEY` from Google AI Studio. This is billed (or free-tier limited) separately
from the Antigravity subscription.

```bash
export GEMINI_API_KEY=...                                   # https://aistudio.google.com/apikey
python3 pipeline/glosses/run_gemini.py --list-models                 # pick the exact Flash model id
python3 pipeline/glosses/run_gemini.py --model <id> --set pilot      # 15 requests
python3 pipeline/glosses/check_apply.py                              # writes pipeline/glosses/work/review.csv
python3 pipeline/glosses/run_gemini.py --model <id> --set full       # 621 requests, after the pilot is approved
```

- Stop and restart freely: batches that already have an answer are skipped.
- `--rpm 8` is the default pace; raise it on a paid key (`--rpm 60`).
- `--dry-run` prints the first request without sending anything.
- Token usage accumulates in `pipeline/glosses/work/out/_usage.json`; multiply by the model's price for the real cost.
- To compare two models, give each its own folder: `--out out_flash`, `--out out_pro`, then `check_apply.py --out out_flash`.

The model id is not hard-coded because I could not verify the exact name of the current Flash
model; `--list-models` prints what the key can use.

## Route B — inside an Antigravity session (no API key)

Give the Antigravity agent this instruction:

> For every file `pipeline/glosses/work/batches/pilot_*.txt` that has no matching
> `pipeline/glosses/work/out/<same name>.json`: delegate to a `flash` subagent. Its input is the full text
> of `pipeline/glosses/prompt.md` followed by the full text of the batch file. Save the subagent's answer —
> the JSON array only, nothing else — as `pipeline/glosses/work/out/<same name>.json`. Do not edit the
> answers. Do not change the prompt. When all are done, run `python3 pipeline/glosses/check_apply.py` and
> report its output, including any rejected files; for a rejected file, delete it and redo that
> batch once.

Then the same with `full_*.txt` after the pilot is approved. `check_apply.py` validates every
answer file against its batch (all 20 entries present, 1–4 headwords each), so answers produced
this way are held to the same format as route A. Token usage is not recorded on this route.

## Step 3 — check, review, apply

```bash
python3 pipeline/glosses/check_apply.py            # report + pipeline/glosses/work/review.csv
python3 pipeline/glosses/check_apply.py --apply    # also write into pipeline/v2db/out/bible_v2_*.sqlite
```

`review.csv` lists every word, most frequent first, with:

- **tier A** — a headword shares its stem with a word RK2011 or Károli really uses; **tier B** — it does not (may still be right).
- **flags** — `uncertain` (the model said so), `ending` (a headword looks inflected), `frequent` (tier B on a word with 20+ occurrences: read these first), `missing`.

Corrections go in `pipeline/glosses/reviewed.csv` with two columns, `strong,headwords` (headwords separated
by `;`). They override the model and are stored as source `reviewed`, which the word panel shows
without the "machine" badge.

`--apply` changes only the local databases. It keeps the previous RK2011 wording in
`pipeline/glosses/work/usage_hu.json`. The cloud database is not touched: its lexicon rows need a separate
update after review (about 14,000 row writes).

## Not verified

- No request has been sent to Gemini: there was no key here. The request format follows Google's
  `generateContent` REST interface; `--list-models` and the pilot are the first real test.
- Checked without a model: batch building, answer validation (rejects wrong or incomplete JSON),
  the review list, and the resume logic's skip of answered batches.
- The quality of Gemini's Hungarian dictionary forms is unknown until the pilot is reviewed.

## Pilot review (2026‑11‑12)

The 300-word pilot was run through route B (Gemini `flash` subagents) and all 15 answer files
passed validation. Claude then read all 300 answers against the evidence.

- Dictionary form is right throughout: verbs in 3rd person singular (`tesz`, `megment`,
  `tábort üt`), nouns in the nominative (`király`, `törvény`), function words with labels.
- Sense order follows usage (ψυχή `élet; lélek`, ἔθνος `pogány; nemzet; nép`).
- It recovered the right meaning where the English gloss was the wrong homograph
  (סוּס `ló`, תִּקְוָה `reménység`, מְרִי `pártütő`) and flagged those as uncertain.
- Clear errors found: 3 of 300 — H7421 `arám; szír` (should be `arámi`), H6811 `Cáir; Seir`
  (Seir is a different place), G3588 lists `az` twice. About ten names carry a second spelling
  variant (`Bitron; Bitrón`). One sense order is debatable (H1540 `elhurcol` before `felfed`).

Changes made after the review:

- `prompt.md`: names get exactly one form (the RK2011 spelling), peoples get the adjective form,
  no repeated headwords, and the evidence outranks a contradicting English gloss.
- `check_apply.py`: tier A now also matches short words (`hit`, `bűn`, `nép`, `te`) and every word
  of a phrase; the `ending` flag fires only when a headword is letter for letter an inflected form
  from the translations. On the pilot: 267 tier A, 33 tier B, 1 `ending`, 2 `frequent`, 6 `uncertain`.
- `pipeline/v2db/fix_lexicon.py`: 45 lexicon entries had the English meaning of a different word spelled the
  same (בַּיִת "place", עִיר "excitement", מִדְבָּר "mouth"); they now carry the meaning that fits how
  the BSB renders the word. The evidence batches were rebuilt so the full run sees the corrected
  English. The script no longer overwrites glosses written by `check_apply.py`.

The pilot answers were produced with the earlier prompt; the full run answers the same words again
and replaces them.
