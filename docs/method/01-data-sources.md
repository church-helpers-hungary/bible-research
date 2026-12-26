# 1. Data sources

Everything starts from verses keyed by OSIS id (`John.3.16`) and words keyed by Strong's number (`G26`, `H7225`). Those two keys
join every later step.

## Texts

| Id | Text | Rights | In this repo |
|---|---|---|---|
| `karoli1908` | Károli 1908 | public domain | no, downloaded |
| `kjv` | King James Version | public domain | no, downloaded |
| `bsb` | Berean Standard Bible | public domain (CC0) | no, downloaded |
| `sblgnt` | SBL Greek NT with STEPBible TAGNT tags | CC BY 4.0 | no, downloaded |
| `wlc` | Westminster Leningrad Codex with TAHOT tags | public domain text, CC BY 4.0 tags | no, downloaded |
| `rk2011` | Revised Károli 2011 | © Veritas Kiadó | **never** |
| `uf`, `ruf` | Újfordítás 1990, Revideált Új Fordítás 2014 | © Magyar Bibliatársulat | **never** |
| `knb` | Káldi-Neovulgáta | © Szent Jeromos Katolikus Bibliatársulat | **never** |
| `efo` | Egyszerű fordítás 2012 | © Bible League International | **never** |

The evaluation also used Brenton's and Swete's Septuagints.

## Reference data

| Source | Gives | Licence |
|---|---|---|
| [STEPBible](https://github.com/STEPBible/STEPBible-Data) TAGNT, TAHOT, TBESG, TBESH | tagged originals, lexicons | CC BY 4.0 |
| STEPBible TIPNR | every named person and place, told apart | CC BY 4.0 |
| [Theographic](https://github.com/robertrouse/theographic-bible-metadata) | events, participants, places | CC BY-SA 4.0 |
| [OpenBible.info](https://www.openbible.info/labs/cross-references/) | 344,799 cross-references with votes, geodata | CC BY 4.0 |
| Berean interlinear tables | the BSB's own Strong's tags | public domain |
| Easton, Smith, ISBE, Hitchcock | Bible dictionary articles | public domain texts |
| [Open Scriptures HebrewLexicon](https://github.com/openscriptures/HebrewLexicon) | Brown-Driver-Briggs | see its repository |
| Nave's Topical Bible | topics, used for evaluation | CC BY 4.0 edition |
| Josephus | a few Herodian family links, marked "not in the Bible" | public domain |

## Scripts

| Script | Does |
|---|---|
| [`evaluation/experiments/data/download_and_preprocess.py`](../../evaluation/experiments/data/download_and_preprocess.py) | downloads the open corpora and writes them verse by verse |
| [`evaluation/experiments/data/build_chunks.py`](../../evaluation/experiments/data/build_chunks.py) | cleans RK2011 and reports verse-numbering differences |
| [`pipeline/v2db/build_local_db.py`](../../pipeline/v2db/build_local_db.py) | builds the SQLite database behind the API |
| [`pipeline/v2db/import_v1_translations.py`](../../pipeline/v2db/import_v1_translations.py) | adds ÚF, RÚF and KNB from a private copy |

## Verse numbers do not agree

Hungarian, English and Hebrew editions number some verses differently. For RK2011 we used the shift markers inside its own source
file instead of a general mapping table. That cut verses without a partner from 121 to 16. The audit per book is in
[`versification_karoli_2011.csv`](../../evaluation/experiments/results/versification_karoli_2011.csv).

Next: [chunking](02-chunking.md)
