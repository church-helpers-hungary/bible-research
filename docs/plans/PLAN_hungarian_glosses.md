# Plan — proper Hungarian dictionary glosses for the lexicon

Written 2026‑11‑12 by Claude. Nothing in this plan has been run.

## 1. The problem

The word panel's "Jelentés" should be what a Hungarian Bible dictionary would give: headwords
(`irigykedik; buzgólkodik; törekszik`), not inflected forms lifted from one translation
(`irigykedik, buzgón, törekedjetek`).

What the lexicon has today (19,570 entries, 13,910 of them used in the Bible text):

| Source | Entries (used) | What it is |
|---|---|---|
| `llm` | 137 | genuine machine-written glosses, e.g. χάρις-style "szeretet, agapé, isteni és felebaráti szeretet" |
| `aligned` | 13,206 | the words RK2011 uses for the number, from the word alignment — inflected, as printed |
| none | 567 | English only |
| unused | 5,660 | Strong's numbers that never occur in the text |

## 2. What "done" means

For every Strong's number that occurs in the text:

- 1–4 Hungarian headwords in dictionary form, most common sense first.
  Verbs in 3rd person singular present (`szeret`), nouns in nominative singular (`szeretet`),
  adjectives in base form.
- For particles, articles, pronouns and prepositions: a short grammatical description
  (`névelő`, `-ban/-ben, között`), as the hand-written `CLEAN_GLOSSES` already do.
- For names: the spelling RK2011 uses (`Dávid`, `Izráel`).
- A stored source and a review status, so the panel can show "Gépileg fordítva" only where true.

The alignment-derived forms are not thrown away. They become a second line in the panel
("Így fordítja az RK2011: …"), which is what they really are.

## 3. Scope and order

| Group | Entries | How |
|---|---|---|
| Names (English gloss capitalised) | about 3,288 | No model. Take the RK2011 form from the alignment and strip the case ending; LLM only as fallback. A few capitalised glosses are not names (`LORD`, `God`, `I`) and go to the next group. |
| Common words | about 10,600 | LLM, with evidence (section 4). |
| Unused numbers | 5,660 | Leave for later; they are never shown from a verse. |

Frequency decides the review effort, because few words carry most of the text:

| Most frequent words | Share of all word occurrences |
|---|---|
| 100 | 47% |
| 607 (every word with 100+ occurrences) | 74% |
| 2,197 (20+ occurrences) | 90% |
| 5,536 (5+ occurrences) | 97% |

4,423 of the 13,910 occur exactly once.

## 4. Evidence given to the model for each word

Translating the bare English gloss is not enough: `be eager` for ζηλόω loses "to envy", and single
words are ambiguous. Each entry gets a small evidence pack, all of it already in the repo:

1. Lemma, transliteration, part of speech (majority morphology code from `verse_tokens`).
2. English gloss and the first ~600 characters of the definition (Abbott‑Smith / BDB; median 126).
3. How RK2011 and Károli 1908 render it: grouped Hungarian forms with counts, from
   `v2db/out/alignments/` (links both methods agreed on).
4. How the BSB renders it: its own tagged words with counts (not machine-made).
5. Number of occurrences.

Rules in the prompt: dictionary form only; order by how the word is actually used in the text
(items 3–4), not by the order of the English definition; no explanation inside the gloss; say
"uncertain" rather than guess when evidence and definition disagree.

Output per entry, as JSON: `strong`, `headwords` (1–4), `kind` (word / name / function),
`uncertain` (true/false), `note` (optional, one clause).

Volume: see section 10 (measured by building the actual evidence text for every word).

## 5. Where to run it (not on this Mac)

| Option | For | Against |
|---|---|---|
| **A. Claude API, batch** (recommended) | Best Hungarian of the options; evidence-following; structured output; small job. | Needs an Anthropic API key and a paid balance. Cost in section 10. |
| B. Open model on UpCloud GPU | Uses capacity already paid for; same runner pattern as `alignment-gpu/run.sh`. | Hungarian dictionary-form quality of open models is uneven; needs a pilot to pick a model, the way the encoder was picked. More engineering (model serving). |
| C. Workers AI text model | No new account; cheap (section 10). | Free allowance alone would take roughly 9–27 days for the smallest suitable model; otherwise needs Workers Paid. Hungarian quality of these open models is untested here. |
| D. Machine-translation model on the English gloss | Cheap. | Translates isolated words without context; cannot use the evidence. Not recommended. |

A session like this one could also do it, but it would consume the plan's usage allowance, which
has already been hit twice during this work.

## 6. Quality control

Automatic, on every entry:

- **Agreement with the alignment.** Does any headword share a stem with the RK2011/Károli forms?
  Yes → tier A. No, and the word is frequent → flagged. (For ζηλόω: `irigykedik`, `buzgólkodik`
  both match.)
- **Form checks.** No English, no case endings on nouns (`-ból`, `-nak`, `-t`), verbs end as a
  3rd‑person form, at most four headwords.
- **Stability.** Entries marked `uncertain` by the model are flagged.

By a person (you, or someone who reads Greek/Hebrew and Hungarian):

- **Pilot:** 300 entries — 100 frequent, 100 middle, 100 once-only, half Greek and half Hebrew —
  reviewed before the full run. The prompt is adjusted from what the review finds.
- **After the full run:** all 607 words with 100+ occurrences (74% of what users click), every
  flagged entry, and a random 200 from the rest to estimate the error rate of what is not reviewed.

Reviewed entries are stored as such and lose the "machine" badge. The review can be done in a
spreadsheet export, or on a small review page next to `/eval`.

## 7. Storage and UI

- `lexicon.gloss_hu` ← headwords; `gloss_hu_source` ← `llm-v2` or `reviewed`.
- New column `usage_hu` ← today's alignment-derived forms (migration `0002`: one `ALTER TABLE`).
- Panel: "Jelentés" shows the headwords; a second line shows "Így fordítja az RK2011: …".
  The interlinear cell shows the first headword only.
- D1: rewriting `gloss_hu` and `usage_hu` is about 19,600 row writes — a fraction of one day's
  free allowance, and it can go up after the main load finishes.
- `v2db/fix_lexicon.py` becomes the step that writes `usage_hu`; a new
  `v2db/apply_glosses.py` writes the headwords from the job output.

## 8. Steps

1. Build the evidence packs (`glosses/prepare_evidence.py`, local, parsing only).
2. Names: derive from the alignment; list the ones with no reliable form.
3. Pilot of 300 on the chosen engine; review; fix the prompt.
4. Full run for the common words.
5. Automatic checks; produce the review list.
6. Human review of the 607 + flagged + sample.
7. Apply to the local databases, add `usage_hu`, update the panel, push to D1.

Steps 1, 2, 5 and 7 need no model. Steps 3–4 are a few hundred requests. Step 6 is the long one:
607 entries plus the flagged ones, at a human pace.

## 9. Decisions needed

1. **Engine:** Claude API (needs a key) or an open model on UpCloud?
2. **Reviewer:** who checks the pilot and the 607 frequent words?
3. **Károli 1908 forms as evidence:** include them (more data, archaic spellings) or RK2011 only?
4. **Unused 5,660 numbers:** skip, or include for completeness?

## 10. Cost calculation

Prices looked up 2026‑11‑12. Token counts are estimates from measured text size, not from a
tokenizer run; the pilot will replace them with real usage figures.

### What was measured

The evidence text was built for every word (lemma, English gloss, definition capped at 600
characters, top 8 RK2011 / Károli / BSB renderings with counts):

| Group | Entries | Characters | UTF‑8 bytes | Per entry |
|---|---|---|---|---|
| Common words | 10,622 | 3,439,252 | 3,879,851 | 323 chars |
| Names | 3,288 | 1,078,106 | 1,170,417 | 327 chars |

### Assumptions (common words only; names need no model)

| Quantity | Low | High | Why a range |
|---|---|---|---|
| Evidence tokens | 1.0 M | 1.8 M | Greek, Hebrew and accented Hungarian take more tokens per character than English; taken as 2.2–4 bytes per token. |
| Instruction overhead | 0.3 M | 0.3 M | 531 requests of 20 entries, about 600 tokens of instructions each. |
| **Input total** | **1.3 M** | **2.1 M** | |
| Visible output | 0.6 M | 1.0 M | 60–90 tokens of JSON per entry. |
| Thinking | 0.1 M | 2.0 M | Current Claude models think by default and thinking is billed as output; how much at low effort is not known until the pilot. |
| **Output total** | **0.7 M** | **3.0 M** | |

### Model cost for the full run

| Engine | Price per million tokens (in / out) | Standard | With batch (50%) | Pilot of 300 |
|---|---|---|---|---|
| Claude Haiku 5.5 | $0.10 / $0.50 | $0.48 – $1.71 | $0.24 – $0.85 | about $0.01 – $0.05 |
| Claude Sonnet 5.5 | $2 / $10 | $9.60 – $34.20 | $4.80 – $17.10 | $0.27 – $0.96 |
| Claude Opus 5.5 | $4 / $20 | $19.20 – $68.40 | $9.60 – $34.20 | $0.54 – $1.92 |
| Claude Fable 5.2 | $8 / $40 | $38.40 – $136.80 | $19.20 – $68.40 | $1.08 – $3.83 |
| Workers AI `gpt-oss-120b` | $0.35 / $0.75 | $0.98 – $2.98 | no batch discount | $0.03 – $0.08 |
| Workers AI `llama-3.3-70b` | $0.293 / $2.253 | $1.96 – $7.37 | no batch discount | $0.05 – $0.21 |
| Open model on UpCloud L40S | €0.83 or €1.11 per hour (two prices are listed for the 8‑core / 64 GB plan; I did not check which applies) | about €1 – €3.50 | — | included |

Notes:

- Claude prices are the first-party API list prices; the batch interface runs asynchronously at
  half price and suits this job (nothing is waiting on the answer).
- Workers AI on the free allowance (10,000 Neurons/day) would take about 9–27 days for
  `gpt-oss-120b` and 18–67 days for `llama-3.3-70b`; on Workers Paid it costs the amounts above.
  My earlier statement that the free allowance was "far below this job's size" was too strong:
  it is slow, not impossible.
- The UpCloud figure assumes 1–3 hours of server time including model download and pilot runs.
  That duration is my estimate, not a measurement; for reference the alignment job used 287 seconds.
- If names were sent to a model as well (not planned), add about 30% to any figure.
- Re-running the full job after a prompt change costs the same again; budget for two full runs.

### What the money does not cover

The larger cost is review time. Reading the 607 most frequent words, the flagged entries and a
200‑word sample is somewhere around 1,500–2,500 entries. At 30–60 seconds each that is roughly
15–40 hours of a person who reads Greek or Hebrew and Hungarian. The number of flagged entries is
unknown until the run, so this is a rough figure.

### Recommendation

Run the 300‑word pilot on two engines side by side — Claude Opus 5.5 and Claude Haiku 5.5 — for
under $2 in total, and have the reviewer compare them blind. If Haiku's Hungarian holds up, the
whole job costs about a dollar; if not, Opus with batch is $10–$35. Either way the model cost is
small next to the review time, so the choice should be made on quality, not price.
