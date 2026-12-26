# Research: biblical descriptions and machine translation into Hungarian

Period: 2026-11-16 to 2026-11-17. Project: bible-research (graph of people, places, groups, events and words,
local API on port 8787, Svelte web page). Day-by-day detail is in `WORKLOG_2026-11-15_graph_phase.md`
(sections 20-27) and the plan in `PLAN_descriptions.md`; this document is the whole story in one place.

## 1. Question

Every person, place, group, event and word in the graph needs a description in Hungarian. Two sub-questions:

1. Where do trustworthy, *biblical* descriptions come from?
2. How do we get all of them into good Hungarian, at a sensible price, without running machine learning on the
   development Mac?

## 2. Sources of description text

| Source | What it gives | How it was loaded | Result |
|---|---|---|---|
| TIPNR (STEPBible) | AI-written summaries and articles per person/place | existing import | kept, shown last |
| Easton's Bible Dictionary (1897) | articles; 124 hand-mapped word articles (`graph/key_words.txt`) | `import_descriptions.py` | kept |
| Wikipedia / Wikidata | 1,225 people, 536 places matched; 155 Hungarian summaries | `import_wikipedia.py` + `wikidata_overrides.txt` | **hidden** (`DESCRIPTION_HIDE`): the user judged it "not biblical"; data kept in `graph.sqlite` |
| BDB Hebrew lexicon outline | 440 words | `import_lexicons.py` | kept |
| Event passages | 490 events: Hungarian RÚF headings and opening verses | `import_event_passages.py` | kept (already Hungarian) |
| Smith's Bible Dictionary (1863) | 2,977 people/places/groups, 1,256 words | `import_dictionaries.py` | added |
| ISBE (1915) | 3,420 people/places/groups, 4,088 words | same, decoding the CrossWire SWORD module | added |
| Hitchcock's Bible Names (1869) | 3,123 name meanings | same | added |

Matching rule for dictionary articles: an article part is given to an entity only if the title carries its name
**and** most of the part's verse references fall among the entity's own verses. Ties and parts with no shared
verse are left out (Smith 350 parts, ISBE 1,483). Name alone is never enough: that is what separates the eight
Simons, six Judases and two Bethlehems. Spot check: 45 person/place and 28 word matches read, none wrong.
Problems found and fixed: an ISBE paragraph numbering gap ("SIMON (2)" lacks "(7)"), the group word
"Christian" treated as a name of Jesus, and Wikipedia mismatches (Simon Thassi, Pharaoh's daughter, Heber/Jael,
Jude) before Wikipedia was hidden.

Licence notes: all dictionary texts are public domain; the ISBE module declares "Public Domain"; the Hugging Face
dataset card for Smith/Hitchcock states no licence (still unclear for redistribution of the dataset itself).

## 3. Choosing the translation engine

### 3.1 Test set

36 texts (name glosses, one-liners, event titles, article passages) built from the real data with the Hungarian
names to use (`translate-gpu/prepare_test.py`), plus 8 extremes: four 1-3 word glosses, one short title, three
whole articles of 5,070 / 5,123 / 11,014 characters. Every model translated, then reviewed its own translation
(two passes). Each output was read by Claude (no Hungarian human reviewer yet).

### 3.2 Free and open models

| Model | Where | Outcome |
|---|---|---|
| Workers AI models (mistral-small-3.1, gpt-oss-120b, llama-4-scout, gemma-4-26b, sea-lion-27b) | Cloudflare, free plan | every one made meaning errors (eunuch -> "kamasz", "hermafrodit", "herceg"; Cyprus -> "Kiberia"); better models (deepseek-v4.1-flash, glm-5.3-flash) are not on the free plan |
| gpt-oss:120b | UpCloud RTX PRO 6000, Ollama | prompt text leaked, "nagypapája", "Filippibében"; review pass often made things worse |
| command-a:111b | same | apostle -> "tanítvány", English notes added; non-commercial licence |
| mistral-large:123b | same | best of the three but still wrong ("Ruth" for "drunk; satisfied"); research-only licence |
| DeepSeek V4 Flash 284B | colibri (MoE expert streaming) | works technically, but network disk gave 25 MB/s; 4.6 min per two-word text; stopped |

Run details: plan GPU-16xCPU-80GB-1xRTXPRO6000, fi-hel2, 600 GB disk, 95 minutes, server destroyed afterwards and
checked. 2xL40S had no capacity in ten zones. Lesson: start the largest download first; three simultaneous
Ollama pulls (205 GB in 37 min) starved the Hugging Face download. Conclusion: no open model tested is fit to
publish without a human reading every text, and the review pass does not reliably help.

### 3.3 Evidence for API models

- WMT26 General MT human evaluation (Hungarian not included): average rank Gemini 3.1 Pro 4.8, GPT 5.5 8.6,
  DeepSeek V4 Pro 17.5, Command A+ 26.0, Google Translate 26.9, GPT OSS 120B 32.1.
- Alconost scoreboard (May 2026), English to Hungarian: Gemini 81.9 first (small sample, n=6).
- No published Hungarian evaluation exists for the newest models (GPT-6.1, Gemini 4, Gemini 3.8 Flash,
  Claude 5.5, DeepSeek V4.1 Flash), so we tested them ourselves.

### 3.4 API test through OpenRouter (about $5 total)

| Model | Short texts | Whole articles | Cost, 36 texts x 2 passes |
|---|---|---|---|
| GPT-6.1 Sol | clean; keeps a wrong glossary form literally | all complete | $0.14 |
| Gemini 3.8 Flash | clean | all complete | $0.28 |
| Gemini 3.1 Pro | clean, even fixed a bad name | 11k-character article cut off (reasoning tokens eat the output limit) | $1.37 |
| Claude Sonnet 5.5 | small liberties, a label leaked once | complete, restructures headings | $0.25 |
| DeepSeek V4.1 Flash | "nagypapája", prompt leaked, mercy seat translated wrongly | empty or cut answers on all three | $0.13 |

The second (review) pass changed little on good models and once added a typo: **one pass is enough**.

Prices (USD per 1M tokens, in/out, read 2026-11-16): GPT-6.1 Sol 2/10 (batch 1/5), Gemini 3.8 Flash 0.75/3.75
(doubles 2027-01-01), Gemini 3.1 Pro 2/12, Claude Sonnet 5.5 2/10, DeepSeek V4.1 Flash 0.15/0.60 off-peak,
Mistral Large 0.5/1.5.

### 3.5 Decision

GPT-6.1 Sol through the OpenAI Batch API (half price, results within 24 hours; the user said slow is fine).
Gemini 3.8 Flash was equally clean and a possible fallback.

## 4. Preparing the names

Translations reuse Hungarian names, and the rule-based names were sometimes inflected ("Filippibe",
"Antiókhiába", "Kénáné"). `translate-api/fix_names.py` asks GPT-6.1 Sol for the dictionary form given the
attested forms and accepts the answer only if it starts like an attested form (first 3 letters, accent-folded)
and is no longer than the longest form. 210 names fixed, cost $1.72, written to table `name_fixes` and pushed
to Neo4j by `graph/sync_names_neo4j.py` (217 changes, no reload). Known wrong: Lo-ruhamah appears as "Hóseás".

## 5. Pipeline

`translate-api/translate_all.py` (`build | sample | advance | watch | status`), state in
`graph/out/translations.sqlite` (tables texts, requests, parts, translations, batches).

- Input: 54,458 distinct English texts, 17.7 M characters, in 6,606 requests. Largest groups: ISBE 7.56 M
  characters, TIPNR articles 3.20 M, lexicon definitions 2.42 M, Smith 1.73 M, Easton 1.73 M.
- Short texts are packed 25 per request as JSON; long ones are cut into parts of at most 6,000 characters.
- System prompt: RÚF/Károli Bible vocabulary, a name glossary, Hungarian reference style, keep tags, Greek,
  Hebrew and pronunciation guides.
- Safeguards: a failed pack is split in half and re-queued (max 3 attempts); a single-instance file lock; the
  database waits up to 120 s for locks. A second hand-started `watch` had crashed with "database is locked"
  because the background watcher held a transaction while sleeping; fixed by committing after each collection.
- OpenAI limits the account to 1,350,000 enqueued tokens, so only about five 400,000-character batches can wait
  at a time. One batch failed with `token_limit_exceeded` early on; its requests were re-queued.
- The watcher collected finished batches every 10 minutes and submitted the next wave.

## 6. Result

| | |
|---|---|
| Texts translated | 54,458 of 54,458, none empty |
| Requests | 6,607 done (1 split) |
| Batches | 45 finished, 3 failed on the queue limit (retried) |
| Tokens | 10,608,778 in, 8,234,369 out |
| Cost | about $51.78 (estimate was $48) plus names $1.72 and tests about $5 |
| Wall time | started 2026-11-16 21:51, finished before 06:54 on 2026-11-17 |

Little visible progress for the first hours was normal: the status line counts a batch only when the whole batch
closes, while OpenAI was already 80-85 % through the first five.

Sample read (one random text per kind): natural Hungarian, correct Bible vocabulary and names (Jóbáb, Ciklag),
tags kept, Hebrew intact. Short kinds (briefs, event titles, glosses, headwords, name meanings) were not yet
read.

## 7. How the translations reach the page

The API looks a translation up by the SHA-1 of the English (`hu_text()` in `scripts/local_api.py`) and adds
`brief_hu`, `summary_hu`, `text_hu`, `title_hu`, event `name_hu`, and on the word route `definition_hu` and a
missing `gloss_hu`. The page shows Hungarian when present, labelled "gépi fordítás" (machine translation), with
a link "eredeti angol szöveg" to the original.

## 8. Limits and open items

1. No human has read the bulk output. A Hungarian reader should check a sample of each kind, in particular
   theological terms, names that appear only in the glossary, and the dictionary articles in the middle of
   long parts.
2. Texts cut into parts could show seams at the cut points.
3. The public site (Worker + D1) has none of the new descriptions, translations or name fixes (step D8).
4. Lo-ruhamah name still wrong; the list of named event passages needs a human check.
5. Smith/Hitchcock dataset licence is unstated.
6. Everything translated is English-source: if a dictionary is re-imported the hash lookup keeps working, but
   changed English text is untranslated until the pipeline is run again (only the new texts are paid for).

## 9. Reproduce or extend

```bash
python3 translate-api/translate_all.py build     # list texts and requests (no cost)
python3 translate-api/translate_all.py sample    # 4 full-price requests as a check
caffeinate -i python3 translate-api/translate_all.py watch   # submit and collect batches
python3 translate-api/translate_all.py status
```

Keys live in `~/.upcloud.env` (never printed). GPU experiments: `translate-gpu/run.sh` (creates and destroys the
server itself). API experiments: `translate-api/test_openrouter.py`, `prepare_sizes.py`, `output/`.

## 10. Validation and samples (2026-11-17)

After the run, all 54,458 texts went through automated checks (`translate-api/validate.py`, `validate2.py`).
No text was empty, identical to the English, or in a foreign script; no prompt text leaked; Hebrew and Greek
were kept. Repairs (backup `graph/out/translations.before-validation.sqlite`): 162 event titles that started
in lowercase were capitalised, 11 TIPNR texts with mixed reference styles were restored to the source form, and
2 Hebrew words were restored (one had become Greek letters). Left alone: 12 TIPNR texts with mixed reference
styles, repeated words that are already in the English source, and "ördög" for "demon" in one event title. The
number-count and English-name-left checks were too noisy to use. A 660-pair review page for a Hungarian reader
is `translate-api/review/review.html`.

Random samples below (English | Hungarian), taken after the repairs. Long texts are cut.


### headword

| English | Hungarian |
|---|---|
| Bilhah (1) | Bilha (1) |
| Deliver | megszabadít |
| Ephron (1) | Efrón (1) |
| Bezalel | Becalél |
| Oholiab | Oholíáb |
| Comfort | vigasztalás |
| Ramath-lehi | Állcsont-magaslat |
| Nob | Nób |
| Pilha | Pilhá |
| Hathach | Haták |

### gloss

| English | Hungarian |
|---|---|
| agino | agino |
| going, travelling | menő, utazó |
| kneaded | gyúrt |
| restitution | visszaszolgáltatás |
| a compact | egyezség |
| a swirl | örvény |
| a strike | ütés |
| to dedicate | odaszentelni |
| stink | bűz |
| from | -ból/-ből |

### name meaning

| English | Hungarian |
|---|---|
| Naarai, young person | Naaraj, fiatal személy |
| a valley; deepness | völgy; mélység |
| how good is God | milyen jó az Isten |
| the song of Juno | Júnó éneke |
| I alone; his joy; his sharpness of wit; his newness | én egyedül; öröme; elméjének élessége; újdonsága |
| same as Ner | ugyanaz, mint Nér |
| beds; places of rest | ágyak; nyugvóhelyek |
| selling | eladás |
| prince or vow of the Lord | az Úr fejedelme vagy fogadalma |
| his son | az ő fia |

### event_title

| English | Hungarian |
|---|---|
| Lame man healed | Egy sánta ember meggyógyítása |
| Lifetime of Seth | Sét élete |
| Jesus Withdraws to Ephraim | Jézus visszavonul Efraimba |
| Jesus in Capernaum | Jézus Kapernaumban |
| Birth of Shem | Sém születése |
| Death of Jared | Járed halála |
| Birth of Methuselah | Matuzsálem születése |
| Birth of Asher | Ásér születése |
| Babylonian Captivity | Babiloni fogság |
| Lifetime of Joshua | Józsué élete |
| 2nd Rejection at Nazareth | második elutasítás Názáretben |
| Lifetime of Jared | Járed élete |

### brief

| English | Hungarian |
|---|---|
| A brook marking the end of Israel's wilderness wanderings | Egy patak, amely Izráel pusztai vándorlásának végét jelzi |
| Witness of Jesus' crucifixion and resurrection | Jézus keresztre feszítésének és feltámadásának tanúja |
| The Baptist, a prophet who prepared the way for Jesus | Keresztelő, próféta, aki előkészítette Jézus útját |
| Levite appointed for the king's matters | A király ügyeinek intézésére kirendelt lévita |
| Kingdom that fought against David | Királyság, amely Dávid ellen harcolt |
| Priest and musician during the dedication of Jerusalem's wall. | Pap és zenész Jeruzsálem falának felszentelése idején. |
| Father of Ben-hadad I, king of Syria | I. Benhadadnak, Arám királyának az apja |
| Son of Bani, a Levite who repaired the wall. | Báni fia, lévita, aki a várfalat javította. |
| Moabite city; its destruction prophesied by Isaiah | Móábi város; pusztulását Ézsaiás jövendölte meg |
| Daughter of Jehoram, saved Joash from Athaliah's massacre. | Jórám leánya, aki megmentette Jóást Ataljá öldöklésétől. |

### summary

| English | Hungarian |
|---|---|
| A location first mentioned at Jos.13.27) referred to as Zaphon (צָפוֹן), or Zaphon (צָפוֹן). | Egy hely, első említése: Jos.13.27); Cáfón (צָפוֹן) vagy Cáfón (צָפוֹן) néven szerepel. |
| A man living at the time of the Patriarchs, first mentioned at Gen.10.28) only referred to as Abimael (אֲבִימָאֵל); son of Joktan; a brother of Almodad, Sheleph, Hazarmaveth, Jerah, Hadoram, Uzal, Diklah, Obal, Sheba, Ophir, Havilah and Jobab. | Az ősatyák idején élt férfi, első említése: Gen.10.28); kizárólag Abimáél (אֲבִימָאֵל) néven szerepel; Joktán fia; Almódád, Selef, Hacarmávet, Jerah, Hadórám, Úzál, Dikla, Ébál, Sába, Ófír, Havílá és Jóbáb testvére. |
| A man from the tribe of Benjamin living at the time of Divided Monarchy, only mentioned at 1Ch.7.10) only referred to as Ehud (אֵהוּד); son of Bilhan; a brother of Jeush, Benjamin, Chenaanah, Zethan, Tarshish and Ahishahar. | Benjámin törzséből származó férfi, aki a megosztott királyság idején élt, és akit csak az 1Ch.7.10) említ, kizárólag Éhúd (אֵהוּד) néven; Bilhán fia; Jeús, Benjámin, Kenaaná, Zétán, Tarsís és Ahisahar testvére. |
| A location near Asia Gog first mentioned at Ezk.38.2) referred to as Magog (מָגוֹג), or Magog (Μαγώγ). | Ázsia Góg közelében fekvő hely, amelyet először az Ezk.38.2) említ, és amelyre Magóg (מָגוֹג), vagy Magóg (Μαγώγ) néven hivatkoznak. |

### lexdef

| English | Hungarian |
|---|---|
| A man of the tribe of Judah living at the time of United Monarchy, first mentioned at Rut.4.17; son of: Obed (H5744); father of: David (H1732), Eliab (H0446I), Abinadab (H0041I), Shimeah (H8093), Nethanel (H5417H), Raddai (H7288), Ozem (H0684), Zeruiah (H6870), Abigail (H0026H)(? | Júda törzséből származó férfi, aki az egységes királyság idején élt; először a Rut.4.17 említi; apja: Óbéd (H5744); gyermekei: Dávid (H1732), Eliáb (H0446I), Abínádáb (H0041I), Simeá (H8093), Netanél (H5417H), Raddaj (H7288), Ócem (H0684), Cerújá (H6870), Abígajil (H0026H)(? |
| - more earnestly diligently, seriously, earnestly than others), i.e. very promptly | - buzgóbban szorgalmasan, komolyan, másoknál buzgóbban), azaz igen készségesen |
| 1. to modulate, sing, warble , (Theocritus Poeta Bucolicus): mostly in Mid., (Theocritus Poeta Bucolicus) (ML) | 1. dallamosan énekelni, énekelni, trillázni, (Theocritus Poeta Bucolicus): többnyire mediális alakban, (Theocritus Poeta Bucolicus) (ML) |
| 1) blessing 2) (source of) blessing 3) blessing, prosperity 4) blessing, praise of God 5) a gift, present 6) treaty of peace | 1) áldás 2) áldás (forrása) 3) áldás, jólét 4) áldás, Isten dicsérete 5) ajándék, adomány 6) békeszerződés |

### tipnr

| English | Hungarian |
|---|---|
| Ebed is mentioned in the book of Judges as the father of Gaal, a man who opposed Abimelech's rule over Shechem. Abimelech was a son of Gideon, the judge who had delivered Israel from the Midianites. After Gideon's death, Abimelech killed his seventy brothers and established himself as king over Shechem (Jdg.9.1-6). However, Gaal son of Ebed arrived in Shechem and gained the trust of the people (Jdg.9.26). Gaal openly challenged Abimelech's authority, questioning his claim to rule over the city (… | Ebed a Bírák könyvében Gaal apjaként szerepel, aki szembeszállt Abímelek Sikem feletti uralmával. Abímelek Gedeonnak, annak a bírának a fia volt, aki megszabadította Izráelt a midjániaktól. Gedeon halála után Abímelek megölte hetven testvérét, és Sikem királyává tette magát (Jdg.9.1-6). Ebed fia, Gaal azonban Sikembe érkezett, és elnyerte a nép bizalmát (Jdg.9.26). Gaal nyíltan kétségbe vonta Abímelek hatalmát, megkérdőjelezve a város feletti uralomra való jogát (Jdg.9.28). Amikor Zebul, a város elöljárója és Abímelek támogatója meghallotta Gaal szavait, követeket küld… |
| Mithredath is mentioned in Ezr.1.8 as the treasurer of King Cyrus of Persia. He played a significant role in the return of the Jewish exiles to Jerusalem and the rebuilding of the Temple. According to the text, King Cyrus issued a decree allowing the Jews to return to their homeland and rebuild the Temple in Jerusalem. As part of this decree, Cyrus ordered Mithredath, his treasurer, to oversee the return of the gold and silver articles that had been taken from the Temple by the Babylonians when… | Mitredátot az Ezr.1.8 Círus perzsa király kincstárnokaként említi. Jelentős szerepet játszott a zsidó foglyok Jeruzsálembe való visszatérésében és a templom újjáépítésében. A szöveg szerint Círus király rendeletet adott ki, amely megengedte a zsidóknak, hogy visszatérjenek hazájukba, és újjáépítsék a jeruzsálemi templomot. E rendelet részeként Círus megparancsolta kincstárnokának, Mitredátnak, hogy felügyelje azoknak az arany- és ezüstedényeknek a visszaadását, amelyeket a babilóniaiak vittek el a templomból, amikor lerombolták Jeruzsálemet és fogságba hurcolták a zsid… |
| Shelemiah is mentioned in Ezr.10.39 as one of the Israelites who had married foreign women during the time of Ezra. After the return from Babylonian exile, Ezra led a reform to purify the community and separate from foreign influences. As part of this reform, the Israelites who had married foreign wives were required to send them away. Shelemiah was among those who agreed to do so, but no further details are given about his life or family. | Selemját az Ezr.10.39 azon izráeliek egyikeként említi, akik Ezsdrás idejében idegen nőket vettek feleségül. A babiloni fogságból való visszatérés után Ezsdrás reformot vezetett a közösség megtisztítására és az idegen hatásoktól való elkülönülésre. E reform részeként az idegen feleséget vett izráelieknek el kellett bocsátaniuk feleségüket. Selemjá is azok között volt, akik beleegyeztek ebbe, de életéről vagy családjáról további részleteket nem közöl a szöveg. |

### easton

| English | Hungarian |
|---|---|
| Habitations, (2 Chr. 26:7; R.V. “Meunim,” Vulg. Ammonitae), a people against whom Uzziah waged a successful war. This word is in Hebrew the plural of Ma’on, and thus denotes the Maonites who inhabited the country on the eastern side of the Wady el-Arabah. They are again mentioned in 1 Chr. 4:41 (R.V.), in the reign of King Hezekiah, as a Hamite people, settled in the eastern end of the valley of Gedor, in the wilderness south of Palestine. In this passage the Authorized Version has “habitation,”… | Lakóhelyek, (2Krón 26,7; R.V. „meúniak”, Vulg. Ammonitae), egy nép, amely ellen Uzzijjá sikeres háborút viselt. Ez a szó a héberben a Ma’on többes száma, és így a meúniakat jelöli, akik a Vádi-el-Arábá keleti oldalán fekvő vidéken laktak. Az 1Krón 4,41 (R.V.) ismét említi őket Ezékiás király uralkodása idején mint hámita népet, amely Gedór völgyének keleti végében, a Palesztinától délre fekvő pusztában telepedett le. Ezen a helyen az Authorized Version „lakóhelyet” ír, tévesen követve Luther fordítását.  Azoknak a felsorolásában is szerepelnek, akikből a templomszolgák… |
| An ancient city on the Euphrates (Gen. 36:37; 1 Chr. 1:48), “Rehoboth by the river.” | Ősi város az Eufrátesz mellett (1Móz 36,37; 1Krón 1,48), „a folyó menti Rehóbót”. |
| Elevation of help, one of the sons of Heman, “the king’s seer in the words of God, to lift up the horn.” He was head of the “four-and-twentieth” course of singers (1 Chr. 25:4, 31). | A segítség felemelése, Hémán egyik fia, aki „a király látnoka volt Isten igéinek dolgában, hogy fölemelje a szarvat”. Ő volt az énekesek „huszonnegyedik” csoportjának vezetője (1Krón 25,4.31). |

### smith

| English | Hungarian |
|---|---|
| (flock of God), son of Barzillai, to whom Saul gave his daughter Merab, although he had previously promised her to David. (1 Samuel 18:19) (B.C. about 1062.) His five sons were amongst the seven descendants of Saul whom David surrendered to the Gibeonites. (2 Samuel 21:8) | (Isten nyája), Barzillaj fia, akihez Saul feleségül adta leányát, Mérabot, bár korábban Dávidnak ígérte őt. (1Sám 18,19) (Kr. e. 1062 körül.) Öt fia is ott volt Saul hét leszármazottja között, akiket Dávid kiszolgáltatott a gibeóniaknak. (2Sám 21,8) |
| (a cloud), one of the "heads of the people" who signed the covenant with Nehemiah. (Nehemiah 10:26) (B.C. 410.) | (felhő), a „nép főemberei” közül való, akik Nehémiással együtt aláírták a szövetséget. (Neh 10,26) (Kr. e. 410.) |
| (soft soil) one of the six cities of Judah, (Joshua 15:62) which were in the district of the Midbar (Authorized Version "wilderness"). | (puha talaj) Júda azon hat városának egyike (Józs 15,62), amelyek a Midbár vidékén voltak (az Authorized Version szerint „puszta”). |

### isbe

| English | Hungarian |
|---|---|
| ke-na'-ni (kenani, "planted"): One of the names mentioned in Ne 9:4, in connection with the constitution of "congregation." If the names represent houses or families, eight Levitical houses probably sang some well-known psalm on this occasion. If they are names of individual representatives, they were probably deputed to recite or chant some special prayer in order to lead the worship of the people. | ke-na'-ni (kenani, „elültetett”): A Neh 9,4-ben említett nevek egyike, a „gyülekezet” megalakulásával kapcsolatban. Ha a nevek házakat vagy családokat jelölnek, akkor valószínűleg nyolc lévita ház énekelt valamilyen jól ismert zsoltárt ezen az alkalmon. Ha egyes képviselők nevei, akkor valószínűleg azzal bízták meg őket, hogy valamilyen különleges imádságot mondjanak vagy énekeljenek, így vezetve a nép istentiszteletét. |
| she-ma'-ya, she-mi'-a (shema`yah (in 2Ch 11:2; 17:8; 31:15; 35:9; Jer 26:20; 29:24; 36:12, shema`yahu), "Jahveh hears"): The name is most frequently borne by priests, Levites and prophets.  (22) Father of the prophet Urijah (Jer 26:20, Codex Vaticanus and Codex Alexandrinus Samaias; Codex Sinaiticus Maseas). | she-ma'-ya, she-mi'-a (shema`yah (a 2Krón 11,2; 17,8; 31,15; 35,9; Jer 26,20; 29,24; 36,12 helyeken shema`yahu), „Jahve meghallgat”): Ezt a nevet leggyakrabban papok, léviták és próféták viselik.  (22) Úrijjá próféta apja (Jer 26,20, Codex Vaticanus és Codex Alexandrinus Samaias; Codex Sinaiticus Maseas). |
| ke-na'-a-na (kena`anah, feminine form of "Canaan," though others explain it as "toward Canaan"): The name of two men:  (2) Father of the false prophet Zedekiah, who encouraged Ahab against Micaiah (1Ki 22:11,24; 2Ch 18:10,23). | ke-na'-a-na (kena`anah, a „Kánaán” nőnemű alakja, bár mások „Kánaán felé” jelentéssel magyarázzák): Két férfi neve:  (2) Cidkijjá hamis próféta apja, aki Míkájehúval szemben bátorította Ahábot (1Kir 22,11.24; 2Krón 18,10.23). |

### bdb

| English | Hungarian |
|---|---|
| כָּבוֹד n.m. and f. abundance, honour, glory 1. abundance, riches 2. honour, splendor, glory, of external condition and circumstances 3. honour, dignity of position 4. honour, reputation, of character 5. my honour, poet. of the seat of honour in the inner man, the noblest part of man 6. honour, reverence, glory, as due to one or ascribed to one 7. glory as the object, of honour, reverence and glor… | כָּבוֹד hn. és nn. fn. bőség, tisztelet, dicsőség 1. bőség, gazdagság 2. tisztelet, pompa, dicsőség, külső állapotról és körülményekről 3. tisztelet, a tisztség méltósága 4. tisztelet, jó hírnév, jellemről 5. az én dicsőségem, költői használatban a belső emberben a tisztelet székhelyéről, az ember legnemesebb részéről 6. tisztelet, hódolat, dicsőség, mint ami valakit megillet, vagy amit valakinek tulajdonítanak 7. dicsőség mint a tisztelet, hódolat és dic… |
| [זָרָה] vb. scatter, fan, winnow (Ar. Arabic cause to fly, scatter (of wind), winnow; Aram. דְּרָא, Syriac; Eth. Ethiopic)— . Qal 1. scatter, the powder into which the golden calf was ground 2. fan, winnow . Niph. be scattered, dispersed, of Israel . Pi. 1. (intens. of Qal) scatter, disperse, esp. of peoples 2. winnow, sift . Pu. be scattered | [זָרָה] ige szétszór, szelel, gabonát szór (ar. arab felröpít, szétszór (szélről), gabonát szór; arámi דְּרָא, szír; et. etióp)— . Qal 1. szétszórja a port, amellyé az aranyborjút őrölték 2. szelel, gabonát szór . Niph. szétszóratik, szétszéled, Izráelről . Pi. 1. (a Qal intenzív alakja) szétszór, szétszéleszt, különösen népekről 2. gabonát szór, rostál . Pu. szétszóratik |
