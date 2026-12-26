# Round 2 worked examples

Ten real questions from [`gemini/questions/questions.csv`](../../evaluation/experiments/questions/questions.csv), each retrieved four ways with **bge-m3**: verse only, window only, pericope only, and all three fused with RRF (k = 60). Every rank below is regenerated from the same vectors and chunk files E7 scored, by [`claude/src/examples_r2.py`](../../evaluation/cross-check/src/examples_r2.py) — no model is loaded and nothing is re-embedded, so these are E7's numbers and not a retelling of them.

**How to read a row.** A hit (⭐) is an expected verse id. Rankings are verse-level: a window or pericope hit expands to all its verses, keeping the best chunk score per verse, and the top 10 allows at most 3 verses from any one pericope. `—` means the level put no expected verse in its top 10. **Passage hit@5** is measured on *chunks* before that expansion — did any of the top 5 chunks contain an expected verse — which is why a pericope row can read `yes` while its Recall@10 is 0.00: the chunk was right, but expanding it gives all its verses the same score, and the 3-per-pericope cap then admits three of them in no meaningful order. That gap between "found the passage" and "ranked the verse" is the whole argument of §2 of the report.

**The questions are not reviewed.** All 100 are still `pending_owner_review`, so an example that looks like a miss may be a question whose answer key is incomplete rather than a retrieval failure. Misses in the sample are left in rather than swapped out.

**On the Hungarian text.** The Hungarian index holds Revised Károli 2011, which is copyrighted and may not be published, so no Hungarian verse text or section heading from it appears here. Hungarian examples give verse ids, and quote **Károli 1908** (public domain) for orientation — a different edition of the same verse, shown so the example is readable, never the text that was indexed. Being a revision of 1908 rather than a fresh translation, the 2011 text is often close to it — the quotes below are the public-domain 1908 wording in every case, and the generator asserts no 2011 verse string appears in this file — so treat the quote as orientation, not as what the index holds. English examples quote the Berean Standard Bible, which is public domain.

Selection is a seed-42 stratified sample (Hungarian: 3 narrow, 2 broad; English: 2 narrow, 3 broad), not a hand-picked set.

## Example 1 — Q001, hu, narrow

> Mit tanít Jézus arról, hogy ne aggódjunk a holnap és a megélhetés miatt?

Corpus: `revised-karoli-2011` · expected: `Matt.6.25`, `Matt.6.34`, `Matt.6.31`, `Luke.12.22`

| Variant | Top 5 verse ids | First hit | R@10 | Passage hit@5 |
|---|---|---|---|---|
| verse | **`Luke.12.22`**⭐ **`Matt.6.25`**⭐ `John.6.35` **`Matt.6.34`**⭐ `Acts.2.31` | 1 | 0.75 | yes |
| window (3 verses, stride 2) | `Matt.6.33` **`Matt.6.34`**⭐ **`Luke.12.22`**⭐ `Luke.12.23` `Luke.12.24` | 2 | 0.50 | yes |
| pericope | **`Luke.12.22`**⭐ `Luke.12.23` `Luke.12.24` `Luke.12.26` **`Matt.6.25`**⭐ | 1 | 0.50 | yes |
| **all three, RRF** | **`Luke.12.22`**⭐ **`Matt.6.34`**⭐ **`Matt.6.25`**⭐ `John.6.35` `Matt.19.18` | 1 | 1.00 | — |

What it found:

- `Luke.12.22` — *Károli 1908, for orientation:* Monda pedig az ő tanítványainak: Annakokáért mondom néktek, ne aggodalmaskodjatok a a ti éltetek felől, mit egyetek; se a ti testetek felől, mibe öltözködjetek.
- `Matt.6.34` — *Károli 1908, for orientation:* Ne aggodalmaskodjatok tehát a holnap felől; mert a holnap majd aggodalmaskodik a maga dolgai felől. Elég minden napnak a maga baja.
- `Matt.6.25` — *Károli 1908, for orientation:* Azért azt mondom néktek: Ne aggodalmaskodjatok a ti éltetek felől, mit egyetek és mit igyatok; sem a ti testetek felől, mibe öltözködjetek. Avagy nem több-é az élet hogynem az eledel, és a test hogynem az öltözet?

Observed: fusion raised Recall@10 from 0.75 to 1.00.

## Example 2 — Q004, hu, narrow

> Melyik zsoltár beszél arról, hogy az Úr a pásztorom és nem szenvedek hiányt?

Corpus: `revised-karoli-2011` · expected: `Ps.23.1`, `Ps.23.2`, `Ps.23.4`, `John.10.11`

| Variant | Top 5 verse ids | First hit | R@10 | Passage hit@5 |
|---|---|---|---|---|
| verse | **`Ps.23.1`**⭐ `Ps.40.17` `Ps.66.20` `Ps.31.1` `Prov.10.22` | 1 | 0.25 | yes |
| window (3 verses, stride 2) | **`Ps.23.1`**⭐ **`Ps.23.2`**⭐ `Ps.23.3` `Ps.65.1` `Ps.65.2` | 1 | 0.50 | yes |
| pericope | **`Ps.23.1`**⭐ **`Ps.23.2`**⭐ `Ps.23.3` `Ps.40.1` `Ps.40.2` | 1 | 0.50 | yes |
| **all three, RRF** | **`Ps.23.1`**⭐ `Ps.41.1` `Ps.62.1` `Ps.20.1` `Ps.65.1` | 1 | 0.50 | — |

What it found:

- `Ps.23.1` — *Károli 1908, for orientation:* Dávid zsoltára. Az Úr az én pásztorom; nem szűkölködöm.
- `Ps.23.2` — *Károli 1908, for orientation:* Fűves legelőkön nyugtat engem, és csendes vizekhez terelget engem.

Observed: fusion raised Recall@10 from 0.25 to 0.50.

## Example 3 — Q021, hu, narrow

> Hol hasonlítja a zsoltáros Isten igéjét a lábunk előtt világító lámpáshoz és ösvényünk világosságához?

Corpus: `revised-karoli-2011` · expected: `Ps.119.105`, `Prov.6.23`, `2Pet.1.19`, `Ps.19.8`

| Variant | Top 5 verse ids | First hit | R@10 | Passage hit@5 |
|---|---|---|---|---|
| verse | **`Ps.119.105`**⭐ `Ps.113.5` **`Prov.6.23`**⭐ `Mark.4.30` `Ps.36.9` | 1 | 0.75 | yes |
| window (3 verses, stride 2) | `2Pet.1.18` **`2Pet.1.19`**⭐ `2Pet.1.20` `Ps.36.9` `Ps.36.10` | 2 | 0.50 | yes |
| pericope | `Isa.59.7` `Isa.59.8` `Isa.59.9` `Isa.59.10` `1Kgs.8.58` | — | 0.00 | no |
| **all three, RRF** | `Isa.59.9` **`Ps.119.105`**⭐ `Rom.13.11` `Isa.59.7` **`2Pet.1.19`**⭐ | 2 | 0.50 | — |

What it found:

- `Ps.119.105` — *Károli 1908, for orientation:* Az én lábamnak szövétneke a te igéd, és ösvényemnek világossága.
- `2Pet.1.19` — *Károli 1908, for orientation:* És igen biztos nálunk a prófétai beszéd is, a melyre jól teszitek, ha figyelmeztek, mint sötét helyen világító szövétnekre, míg nappal virrad, és hajnalcsillag kél fel szívetekben;

Observed: fusion pushed the first hit from rank 1 down to 2; pericope-only found nothing in its top 10 while verse-only did; fusion lowered Recall@10 from 0.75 to 0.50.

## Example 4 — Q034, hu, broad

> Hogyan imádkozzunk helyesen, hogy Isten meghallgassa a könyörgésünket?

Corpus: `revised-karoli-2011` · expected: `1John.5.14`, `Jas.5.16`, `Matt.6.6`, `Mark.11.24`, `Ps.145.18`

| Variant | Top 5 verse ids | First hit | R@10 | Passage hit@5 |
|---|---|---|---|---|
| verse | `Job.27.9` `Ps.54.2` `Ps.130.2` `Ps.86.6` `Dan.9.18` | — | 0.00 | no |
| window (3 verses, stride 2) | `Dan.9.17` `Dan.9.18` `Dan.9.19` `2Chr.6.39` `2Chr.6.40` | — | 0.00 | no |
| pericope | `Ps.119.169` `Ps.119.170` `Ps.119.171` `1Kgs.8.28` `1Kgs.8.29` | — | 0.00 | no |
| **all three, RRF** | `Ps.86.6` `Dan.9.18` `1Kgs.8.30` `2Chr.6.40` `Dan.9.19` | — | 0.00 | — |

Observed: no variant found an expected verse in its top 10.

## Example 5 — Q049, hu, broad

> Mit mond a Biblia az igazságosságról és a megvesztegetés tilalmáról a bíráskodásban?

Corpus: `revised-karoli-2011` · expected: `Exod.23.8`, `Deut.16.19`, `Mic.6.8`, `Amos.5.24`, `Prov.17.23`

| Variant | Top 5 verse ids | First hit | R@10 | Passage hit@5 |
|---|---|---|---|---|
| verse | `Job.8.3` `2Cor.3.9` `Job.36.23` `Job.34.31` `Num.23.8` | — | 0.00 | no |
| window (3 verses, stride 2) | `Ps.7.9` `Ps.7.10` `Ps.7.11` `Rev.22.10` `Rev.22.11` | — | 0.00 | no |
| pericope | `Deut.1.16` `Deut.1.17` `Deut.1.18` `Lev.26.17` `Lev.26.18` | — | 0.00 | no |
| **all three, RRF** | `Ps.7.9` `Ps.7.11` `Rev.22.11` `Ezek.18.24` `Ezek.18.5` | — | 0.00 | — |

Observed: no variant found an expected verse in its top 10.

## Example 6 — Q055, en, narrow

> Where did Peter ask Jesus if he should forgive someone up to seven times?

Corpus: `bsb` · expected: `Matt.18.21`, `Matt.18.22`, `Luke.17.4`

| Variant | Top 5 verse ids | First hit | R@10 | Passage hit@5 |
|---|---|---|---|---|
| verse | **`Matt.18.21`**⭐ **`Luke.17.4`**⭐ `Mark.8.5` **`Matt.18.22`**⭐ `John.13.6` | 1 | 1.00 | yes |
| window (3 verses, stride 2) | **`Matt.18.21`**⭐ **`Matt.18.22`**⭐ `Matt.18.23` `John.21.17` `John.21.18` | 1 | 0.67 | yes |
| pericope | **`Matt.18.21`**⭐ **`Matt.18.22`**⭐ `Matt.18.23` `Matt.18.26` `John.21.15` | 1 | 0.67 | yes |
| **all three, RRF** | **`Matt.18.21`**⭐ **`Matt.18.22`**⭐ `John.21.17` `John.21.15` `John.21.19` | 1 | 1.00 | — |

What it found:

- `Matt.18.21` — Then Peter came to Jesus and asked, “Lord, how many times shall I forgive my brother who sins against me? Up to seven times?”
- `Matt.18.22` — Jesus answered, “I tell you, not just seven times, but seventy-seven times!
- `Luke.17.4` — Even if he sins against you seven times in a day, and seven times returns to say, ‘I repent,’ you must forgive him.”

## Example 7 — Q058, en, narrow

> Where does Paul write that he can do everything through Christ who gives him strength?

Corpus: `bsb` · expected: `Phil.4.13`, `2Cor.12.9`, `Eph.6.10`, `Isa.40.29`

| Variant | Top 5 verse ids | First hit | R@10 | Passage hit@5 |
|---|---|---|---|---|
| verse | **`Phil.4.13`**⭐ `John.4.29` `Acts.19.11` `2Tim.1.1` `Ps.18.32` | 1 | 0.50 | yes |
| window (3 verses, stride 2) | `1Pet.5.10` `1Pet.5.11` `1Pet.5.12` `Rom.16.25` `Rom.16.26` | — | 0.00 | no |
| pericope | `Eph.3.14` `Eph.3.15` `Eph.3.16` `2Cor.1.20` `2Cor.1.21` | — | 0.00 | no |
| **all three, RRF** | `Eph.3.18` `Gal.1.1` `Rom.15.19` `2Tim.1.1` `Rom.16.25` | 10 | 0.25 | — |

What it found:

- `2Cor.12.9` — But He said to me, “My grace is sufficient for you, for My power is perfected in weakness.” Therefore I will boast all the more gladly in my weaknesses, so that the power of Christ may rest on me.

Observed: fusion pushed the first hit from rank 1 down to 10; pericope-only found nothing in its top 10 while verse-only did; fusion lowered Recall@10 from 0.50 to 0.25.

## Example 8 — Q079, en, broad

> How should I forgive someone who hurt me deeply when I struggle to let go of resentment?

Corpus: `bsb` · expected: `Eph.4.32`, `Col.3.13`, `Matt.6.14`, `Matt.6.15`, `Mark.11.25`

| Variant | Top 5 verse ids | First hit | R@10 | Passage hit@5 |
|---|---|---|---|---|
| verse | `Job.16.6` **`Col.3.13`**⭐ `2Cor.2.7` `Ps.6.3` `Ps.38.5` | 2 | 0.20 | yes |
| window (3 verses, stride 2) | `Eph.4.31` **`Eph.4.32`**⭐ `2Cor.2.5` `2Cor.2.6` `2Cor.2.7` | 2 | 0.20 | yes |
| pericope | `Rom.12.14` `Rom.12.15` `Rom.12.16` `2Cor.2.1` `2Cor.2.2` | — | 0.00 | no |
| **all three, RRF** | `2Cor.2.7` **`Eph.4.32`**⭐ `Job.16.6` `Ps.38.5` `2Cor.2.5` | 2 | 0.20 | — |

What it found:

- `Eph.4.32` — Be kind and tenderhearted to one another, forgiving each other just as in Christ God forgave you.

Observed: pericope-only found nothing in its top 10 while verse-only did.

## Example 9 — Q097, en, broad

> What does the Bible say about drunkenness, sobriety, and self-control?

Corpus: `bsb` · expected: `Eph.5.18`, `Prov.20.1`, `Prov.23.20`, `1Pet.5.8`, `Gal.5.23`

| Variant | Top 5 verse ids | First hit | R@10 | Passage hit@5 |
|---|---|---|---|---|
| verse | `Jer.25.27` `1Cor.15.34` `Titus.1.7` **`Eph.5.18`**⭐ `Ezek.23.34` | 4 | 0.20 | yes |
| window (3 verses, stride 2) | `1Thess.5.7` `1Thess.5.8` `1Thess.5.9` `Jer.25.27` `Jer.25.28` | 7 | 0.20 | yes |
| pericope | `1Cor.10.1` `1Cor.10.2` `1Cor.10.3` `1Cor.11.25` `1Cor.11.26` | — | 0.00 | yes |
| **all three, RRF** | `Ezek.23.34` `Jer.25.27` `1Thess.5.8` `1Thess.5.7` **`Prov.23.20`**⭐ | 5 | 0.40 | — |

What it found:

- `Prov.23.20` — Do not join those who drink too much wine or gorge themselves on meat.
- `Eph.5.18` — Do not get drunk on wine, which leads to reckless indiscretion. Instead, be filled with the Spirit.

Observed: fusion pushed the first hit from rank 4 down to 5; pericope-only found nothing in its top 10 while verse-only did; fusion raised Recall@10 from 0.20 to 0.40.

## Example 10 — Q099, en, broad

> What does the Bible command regarding fair justice and refusing bribes?

Corpus: `bsb` · expected: `Exod.23.8`, `Deut.16.19`, `Mic.6.8`, `Amos.5.24`, `Prov.17.23`

| Variant | Top 5 verse ids | First hit | R@10 | Passage hit@5 |
|---|---|---|---|---|
| verse | **`Deut.16.19`**⭐ `2Chr.19.7` `Job.31.14` `Isa.5.23` **`Exod.23.8`**⭐ | 1 | 0.40 | yes |
| window (3 verses, stride 2) | `Deut.16.18` **`Deut.16.19`**⭐ `Deut.16.20` `Exod.20.13` `Exod.20.14` | 2 | 0.20 | yes |
| pericope | `Deut.16.18` **`Deut.16.19`**⭐ `Deut.16.20` `Exod.23.1` `Exod.23.2` | 2 | 0.20 | yes |
| **all three, RRF** | **`Deut.16.19`**⭐ **`Exod.23.8`**⭐ `Amos.5.12` `Deut.16.18` `Deut.16.20` | 1 | 0.40 | — |

What it found:

- `Deut.16.19` — Do not deny justice or show partiality. Do not accept a bribe, for a bribe blinds the eyes of the wise and twists the words of the righteous.
- `Exod.23.8` — Do not accept a bribe, for a bribe blinds those who see and twists the words of the righteous.

## What the ten examples show

| Question | Lang | Tag | R@10 verse | R@10 fused | First hit verse | First hit fused | First hit pericope |
|---|---|---|---|---|---|---|---|
| `Q001` | hu | narrow | 0.75 | 1.00 | 1 | 1 | 1 |
| `Q004` | hu | narrow | 0.25 | 0.50 | 1 | 1 | 1 |
| `Q021` | hu | narrow | 0.75 | 0.50 | 1 | 2 | — |
| `Q034` | hu | broad | 0.00 | 0.00 | — | — | — |
| `Q049` | hu | broad | 0.00 | 0.00 | — | — | — |
| `Q055` | en | narrow | 1.00 | 1.00 | 1 | 1 | 1 |
| `Q058` | en | narrow | 0.50 | 0.25 | 1 | 10 | — |
| `Q079` | en | broad | 0.20 | 0.20 | 2 | 2 | — |
| `Q097` | en | broad | 0.20 | 0.40 | 4 | 5 | — |
| `Q099` | en | broad | 0.40 | 0.40 | 1 | 1 | 2 |

On this sample of 10, fusion raised Recall@10 on 3, lowered it on 2 and left it unchanged on 5. Pericope-only found nothing in its top 10 on 4 questions that verse-only answered, which is the §2 finding in miniature. 2 questions were missed by every variant.

Ten examples are an illustration, not a measurement — the numbers that carry weight are in [`report.md`](report.md) §2 with their bootstrap intervals. Reproduce this file with:

```bash
cd claude && ./.venv/bin/python src/examples_r2.py
```
