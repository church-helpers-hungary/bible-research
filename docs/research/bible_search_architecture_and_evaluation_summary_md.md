# Bibliai Keresőrendszer — Teljes Architektúra és Kiértékelési Dokumentáció

> **Összefoglaló dokumentum:** Tartalmazza a teljes kutatási handoff (`bible-research-handoff-2026-11-08.tar.gz`), a technikai specifikáció (`Bible Vector + Graph Systems Technical Comparison.md`), valamint a konzultáció során felmerült összes kérdés és válasz strukturált, szakmai szintézisét.

---

## Tartalomjegyzék
1. [A csatolt források áttekintése és elemzése](#1-a-csatolt-források-áttekintése-és-elemzése)
2. [A Round 2 kísérleti fázis (E5–E9) kiértékelése](#2-a-round-2-kísérleti-fázis-e5e9-kiértékelése)
3. [Chunking és tördelési méretek (Miért nem 93.3k?)](#3-chunking-és-tördelési-méretek-miért-nem-933k)
4. [A könyvcímek szerepe az embeddelés előtt](#4-a-könyvcímek-szerepe-az-embeddelés-előtt)
5. [Az angol nyelvű keresés architektúrája](#5-az-angol-nyelvű-keresés-architektúrája)
6. [Az eredeti nyelvek (héber és görög) kezelése](#6-az-eredeti-nyelvek-héber-és-görög-kezelése)
7. [Nyelvészeti alapok: Felszíni alak (Surface) vs. Lemma](#7-nyelvészeti-alapok-felszíni-alak-surface-vs-lemma)
8. [Dense vs. Sparse vektorok és a BM25 működése](#8-dense-vs-sparse-vektorok-és-a-bm25-működése)
9. [Felhasználói keresési utak és szótári lefedettség](#9-felhasználói-keresési-utak-és-szótári-lefedettség)

---

## 1. A csatolt források áttekintése és elemzése

### 1.1. `bible-research-handoff-2026-11-08.tar.gz`
A kutatási handoff csomag a Round 1 és Round 2 mérések teljes kód- és adatbázis-állományát tartalmazza (a reprodukálható, több gigabájtos súlyok és jogvédett szövegek nélkül):
* **Futtató szkriptek:** `build_chunks.py`, `build_questions.py`, `build_queries_bundle.py`, `download_and_preprocess.py`.
* **Infrastruktúra:** OpenTofu / Terraform konfigurációk (`main.tf`, `cloud-init.yaml`, `run.sh`), amelyek az UpCloud L40S GPU szerver felállítását és automatikus lebontását végezték.
* **Eredménytáblázatok és audit:** `report.md`, `gpu_stats.json`, `e5.csv`, `e6_fixed.csv`, `e7.csv`, `e8.csv`, `e9_concordance.csv`, `e4.csv`, `research-gemini-claude.txt`.

### 1.2. `Bible Vector + Graph Systems Technical Comparison.md`
A létező bibliai szemantikai és gráfkereső rendszerek műszaki auditja:
* **Egyetlen valódi hibrid rendszer:** Egyedül a `nirajagarwal/bible-mcp` integrálja egyetlen SQLite adatbázisban a versvektorokat, az FTS5 BM25 kulcsszavas keresést és a típusos fogalmi gráfot (viszont PolyForm Noncommercial licencű).
* **Alapelvek:**
  1. *A vers az atomi kulcs:* Minden sor kanonikus OSIS referenciát hordoz; az ablakok és perikópák erre épülnek.
  2. *Vektorok találnak, a gráf magyaráz:* A puszta koszinusz-hasonlóság nem teológiai kapcsolat; kurált élek (OpenBible TSK, Theographic entitások) szükségesek a magyarázathoz.
  3. *A címkék éleken élnek:* A témák és kategóriák nem a verseken, hanem kapcsolótáblákon helyezkednek el forrásmegjelöléssel.

---

## 2. A Round 2 kísérleti fázis (E5–E9) kiértékelése

A Round 2 kísérlet a valós felhasználói kérdések visszakeresési pontosságát, a tördelési szinteket és az eredeti nyelvi lefedettséget vizsgálta.

### Döntési Mátrix a 6 Alapkérdésre

| # | Kutatási kérdés | Hivatalos döntés | Mérési eredmények és indoklás |
| :--- | :--- | :--- | :--- |
| **1.** | **Melyik modell kérdésekhez? Megéri az M6 a GPU-t?** | **Alapértelmezett: M1 (`bge-m3`)**<br>*(Csúcs: M7 `Qwen3-8B`)* | M1 Recall@10: **0.4073** (CPU-n és Cloudflare Workers AI-on is fut). M7: **0.5073**, de 17,3 GB VRAM-ot igényel. **M6 (4B) nem éri meg a GPU-t:** a magyar korpuszon nincs szignifikáns előnye az M1-gyel szemben ($\Delta = +0.0117$, intervallum: $[-0.0603, +0.0787]$). |
| **2.** | **Melyik tördelési szint kell élesbe?** | **Vers + Ablak + Perikópa (RRF, $k=60$)** | **A perikópa önmagában tilos:** szűk kérdéseknél drasztikus pontosságcsökkenést okoz (Recall@10: $-0.1767$). A három szint RRF fúziója viszont a tág kérdések találati arányát (HitRate@5) **0.3600-ról 0.8400-ra emeli**. |
| **3.** | **Segít-e a perikópa-címsorok beágyazása?** | **Igen, de csak a `bge-m3`-nál** | Csak a `bge-m3` esetén hozott konzisztens javulást mindhárom korpuszon ($+0.0050 \dots +0.0314$ Recall@10). Nagyobb modelleknél felesleges token-zajt okoz. |
| **4.** | **Megveri-e a 2011-es Revideált Károli az 1908-ast (E5)?** | **Igen, minden konfigurációban** | A modernizált helyesírás miatt a `bge-m3` hu $\to$ en Recall@1 értéke **0.9130-ról 0.9620-ra javult** ($+4.9\%$). *(Jogvédett szöveg, nem publikálható nyíltan).* |
| **5.** | **Megéri-e a Strong TF-IDF és a neurális modellek fúziója (E8)?** | **Hébernél igen, görögnél nem; csak a vers szinten** | Héberben a TF-IDF + BEREL fúzió szignifikáns többletet ad: Recall@10 **0.1929 $\to$ 0.2223** ($\Delta = +0.0295$). Görög ÚSZ-nél a TF-IDF + SPhilBERTa fúzió nem szignifikáns, marad a tiszta Strong TF-IDF. |
| **6.** | **Hogyan működik a magyar jelentés $\to$ Strong keresés (E9)?** | **Működik, de csak az angol glosszákon át** | A `bge-m3` tisztán szemantikai alapon (magyar lekérdezés $\to$ angol glosszák) **0.6200 HitRate@5** értéket ér el. A magyar glossza-tesztkészlet adatbeszivárgás miatt értékelhetetlen volt. |

### Menet közben feltárt és javított audit-hibák
1. **Flooding Cap kódhiba (`eval_e7.py`):** A perikópa-azonosító levágásánál használt `.split("__p")[0]` kifejezés minden perikópát azonosnak látott a névben lévő `__pericope__` tag miatt, így a top 10-et globálisan 3 versre korlátozta. A javított re-score (`eval_e7_fixed.py`) után minden mérési szám emelkedett, de a levont következtetések stabilak maradtak.
2. **E9 Data Leakage:** A gépi magyar glosszák és a tesztkérdések ugyanabból a teológiai szótárból készültek, így a karakteres kereső 100%-ot ért el szó szerinti egyezéssel. Emiatt a jelentés csak az angol glosszákon mért tiszta eredményeket tekinti validnak.
3. **UpCloud L40S infrastruktúra-hatékonyság:** A teljes 982 371 darabos beágyazás **55.5 perc tiszta GPU-időt** vett igénybe. A VM 96.6 perc után automatikusan megsemmisült, a teljes felhős költség mindössze **€2.22** volt.

---

## 3. Chunking és tördelési méretek (Miért nem 93.3k?)

Gyakori kérdés, hogy ha a Bibliában ~31 102 vers van, és 3 réteget (vers, ablak, perikópa) használunk, miért **55 783 vektor** jön létre a várt $3 \times 31\,102 \approx 93\,306$ helyett?

### A rétegek képzési logikája
Az ablakok és a perikópák nem versenként jönnek létre, hanem több verset fognak össze:

1. **Vers szint (`verse`):** Minden vers 1 önálló vektor.
   $$\text{Vektorok száma} = \mathbf{31\,102}$$
2. **Ablak szint (`window`):** 3 verses csúszóablakok 2-es lépésközzel (`stride=2`, 1 vers átfedés), perikópahatáron nem lépnek át.
   $$\text{Vektorok száma} = \mathbf{15\,119}\quad (\approx \text{a versek fele})$$
3. **Perikópa szint (`pericope`):** A Biblia ~1 665 szerkesztett fejezeti témablokkja, amelyek 409 token felett ~200 tokenes darabokra lettek vágva 1 vers átfedéssel.
   $$\text{Vektorok száma} = \mathbf{9\,562}$$

$$\text{Összesen} = 31\,102 + 15\,119 + 9\,562 = \mathbf{55\,783\text{ vektor}}$$

### Memóriaszükséglet (`bge-m3`, 1024 dimenzió, float16):
$$\text{Méret} = 55\,783 \times 1024 \times 2\text{ bájt} = 114\,243\,584\text{ bájt} \approx \mathbf{108,95\text{ MB}}$$

---

## 4. A könyvcímek szerepe az embeddelés előtt

**Kérdés:** Érdemes-e a versek szövege elé beilleszteni a könyv nevét az embeddelés előtt (pl. *„Máté evangéliuma 6:25: Ne aggódjatok...”*)?

**Válasz: Határozottan NEM a vers szinten.**

### Miért rontaná a keresést?
1. **A könyvcím torzítja a sűrített vektort:** Egy vers mindössze 15–35 szóból áll. Ha a szöveg elé illesztjük a könyv nevét, a könyv neve és műfaji kategóriája aránytalanul nagy súlyt kap a vektorban.
2. **Párhuzamok szétcsúszása:** A szinoptikus párhuzamok (pl. Máté 6:25 és Lukács 12:22) szemantikai távolsága megnőne pusztán azért, mert az egyikben a *„Máté”*, a másikban a *„Lukács”* token szerepel.
3. **A kontextus helye a perikópa:** A mérések igazolták, hogy a kontextus előre fűzése a **perikópák szintjén** működik (+67.8% Recall@10 javulás a címkékkel), míg a **vers szintnek** meg kell maradnia a tiszta, közvetlen fogalmi reprezentációnál.

**Helyes megoldás:** A könyv nevét (`book: Matt`) és a hivatkozást strukturált metaadatként tároljuk az indexben, lehetővé téve a precíz SQL/Metadata szűrést.

---

## 5. Az angol nyelvű keresés architektúrája

Az angol keresés felépítése módszertanilag követi a magyart, de a modellek viselkedésében jelentős különbség mutatkozott.

### 5.1. Szövegforrás
* **Berean Standard Bible (BSB):** Teljesen közkincs (**Public Domain / CC0**), szabadon használható és terjeszthető, valamint gyárilag tartalmazza a szakaszcímeket (`\s1`, `\s2`).

### 5.2. Modellválasztás: bge-m3 vs. Qwen3
Angol nyelven a nagyobb Qwen modellek szignifikánsan jobban teljesítettek, mint magyarul:

| Modell | Dimenzió | Angol Recall@10 | Angol HitRate@5 | Futtatási környezet |
| :--- | :---: | :---: | :---: | :--- |
| **M1 (`BAAI/bge-m3`)** | 1024d | **0.4490** | **1.0000** | **CPU / Cloudflare Workers AI** |
| **M6 (`Qwen3-4B`)** | 2560d | **0.5460** | **1.0000** | Dedikált GPU / Fizetős API |
| **M7 (`Qwen3-8B`)** | 4096d | **0.5737** | **1.0000** | 17 GB VRAM, GPU szerver |

* **Döntés:**
  * **Költséghatékony / szervermentes út:** Maradás a **`bge-m3`**-nál. Angol kérdésekre a 3 szintes fúzióval elérte a **100%-os HitRate@5-öt** (minden kérdésre ott volt a helyes felelet az első 5 találatban), miközben ugyanaz az infrastruktúra szolgálja ki a magyart és az angolt.
  * **GPU-s csúcsminőség:** Ha van dedikált GPU, az **M6 (`Qwen3-4B`)** választandó (+10% Recall@10).

### 5.3. Vektorméretek (BSB Angol)
* Vers: 31 086 | Ablak: 14 811 | Perikópa címmel: 6 609
* **Összesen:** **52 506 vektor** (~102,5 MB float16-ban `bge-m3`-mal).

---

## 6. Az eredeti nyelvek (héber és görög) kezelése

A rendszer nem próbálja meg a héber és görög szövegeket ugyanabba a vektortérbe kényszeríteni a magyar és angol kérdésekkel. Helyette egy **kétlépcsős, híddal összekötött architektúra** valósul meg:

```
[1. Felhasználói kérdés (HU / EN)]
               ↓
    bge-m3 többnyelvű beágyazás (3 szintű RRF fúzió)
               ↓
[2. Megtalált releváns vers (pl. Rom.4.3)]
               ↓  (HÍD: kanonikus verse_id / OSIS kulcs)
[3. Eredeti szöveg lekérése (SBLGNT görög vagy WLC héber)]
               ↓
[4. Eredeti nyelvi hasonlóság / párhuzamok keresése]
       → Hébernél: Strong TF-IDF + fagyasztott BEREL 3.0 fúzió (vers-szint)
       → Görögnél: Tiszta Strong TF-IDF (vers-szint)
               ↓
[5. Esetleges szótári visszakeresés (E9)]
       → Strong-szám, lemma, transzliteráció (SQL / FTS5)
```

### Miért nem a `bge-m3` végzi a héber/görög párhuzamkeresést?
1. **A feladat jellege:** A bibliai párhuzamkeresés (*„hol fordul elő hasonló megfogalmazás?”*) a valóságban **lexikális átfedési feladat**.
2. **Eredmények:**
   * **Görög (ÚSZ):** A **Strong TF-IDF (0.2046)** önmagában megverte az összes neurális modellt. A neurális fúzió nem hozott szignifikáns javulást, így maradt a tiszta Strong TF-IDF.
   * **Héber (ÓSZ):** A **Strong TF-IDF + BEREL 3.0 fúzió** szignifikáns ugrást hozott (**0.2223**, $\Delta = +0.0295$).
3. **Kizárólag vers-szinten:** Az eredeti nyelveknél a perikópa és ablak szintek lerontották a pontosságot, itt kizárólag a vers-szintű index működik.

---

## 7. Nyelvészeti alapok: Felszíni alak (Surface) vs. Lemma

A bibliai adatbázisokban minden vers szavanként normalizálva, relációs táblában van tárolva.

### 7.1. Fogalmak
* **`surface` (Felszíni alak):** A szövegben kinyomtatott, ragozott forma minden ékezettel és pontozással (pl. görög *ἠγάπησεν*, héber *בְּרֵאשִׁית*).
* **`surface_n` (Tisztított felszíni alak):** Ékezetektől, magánhangzó-pontozástól (*nikud*) és nagybetűktől megtisztított szóalak gyors szöveges kereséshez.
* **`lemma` (Szótári alapalak):** A szó kanonikus, ragozatlan szótári alakja (pl. görög *ἀγαπάω*, héber *רֵאשִׁית*, magyar *szeret*, *kezdet*).
* **`strong` (Strong-kód):** A nyelvtantól független numerikus azonosító (pl. `G25`, `H7225`).

### 7.2. Vizuális Szétbontás Mind a 4 Nyelven

#### 1Mózes 1:1 (Héber Ószövetség)
* **Héber:** בְּרֵאשִׁית בָּרָא אֱלֹהִים אֵת הַשָּׁמַיִם וְאֵת הָאָרֶץ׃
* **Angol (BSB):** *In the beginning God created the heavens and the earth.*
* **Magyar (Károli):** *Kezdetben teremté Isten az eget és a földet.*

| Nyelv | `surface` (nyomtatott) | `surface_n` (tisztított) | `lemma` (szótári alap) | `strong` | Morfológiai magyarázat |
| :--- | :--- | :--- | :--- | :---: | :--- |
| **Héber** | **בְּרֵאשִׁית** | בראשית | **רֵאשִׁית** | `H7225` | Elöljáró (*bə-*) + Nőnemű főnév |
| **Héber** | **בָּרָא** | ברא | **בָּרָא** | `H1254` | Qal ige, Perfektum (Múlt), E/3 |
| **Héber** | **הַשָּׁמַיִם** | השמים | **שָׁמַיִם** | `H8064` | Névelő (*ha-*) + Többes számú főnév |
| **Angol** | **created** | created | **create** | `H1254` | Múlt idejű igealak |
| **Angol** | **heavens** | heavens | **heaven** | `H8064` | Többes számú főnév |
| **Magyar** | **Kezdetben** | kezdetben | **kezdet** | `H7225` | Főnév határozóraggal (*-ben*) |
| **Magyar** | **teremté** | teremte | **teremt** | `H1254` | Múlt idejű ragozott ige |
| **Magyar** | **eget** | eget | **ég** | `H8064` | Tárgyragos főnév (*-t*) |

#### János 3:16 részlet (Görög Újszövetség)
* **Görög:** ...ἠγάπησεν ὁ Θεὸς τὸν κόσμον...
* **Angol:** *...God loved the world...*
* **Magyar:** *...szerette Isten a világot...*

| Nyelv | `surface` (nyomtatott) | `surface_n` (tisztított) | `lemma` (szótári alap) | `strong` | Morfológiai magyarázat |
| :--- | :--- | :--- | :--- | :---: | :--- |
| **Görög** | **ἠγάπησεν** | ηγαπησεν | **ἀγαπάω** | `G25` | Aorisztosz cselekvő ige, E/3 |
| **Görög** | **κόσμον** | κοσμον | **κόσμος** | `G2889` | Főnév, Tárgyeset, Hímnem |
| **Angol** | **loved** | loved | **love** | `G25` | Múlt idejű ige |
| **Magyar** | **szerette** | szerette | **szeret** | `G25` | Múlt idejű ragozott ige |

---

## 8. Dense vs. Sparse vektorok és a BM25 működése

### 8.1. TF-IDF Súlyok
Egy szó fontossága egy adott versben:
$$\text{TF-IDF} = \text{TF}(\text{gyakoriság a versben}) \times \ln\left(\frac{N}{\text{DF}(\text{előfordulás a Bibliában})}\right)$$
* A gyakori szavak súlya közel 0.
* A ritka teológiai kulcsszavak súlya magas.

### 8.2. Mi a Sparse (Ritka) vektor és miért ritka?
A héber Ószövetségben 8 674 különböző Strong-kód van. Egy vers viszont csak 10–20 szóból áll.
* A vektor hossza: 8 674 dimenzió.
* A nem-nulla elemek aránya: $\frac{15}{8674} \approx 0{,}17\%$.
* **A vektor 99,83%-a tiszta nulla.** Ezt CSR (*Compressed Sparse Row*) formátumban tároljuk, ami drasztikusan gyorsítja a skaláris szorzatot és minimalizálja a memóriát.

### 8.3. Létrejön-e Sparse vektor és Strong-kód minden BM25 keresésnél?
**Nem automatikusan.**
1. **A BM25 nem vektorokat képez:** A valóságban egy **fordított indexet (*inverted index*)** használ (mint a könyvek tárgymutatója: `szó -> [vers_id-k listája]`).
2. **Magyar nyelvi akadály:** Angolban a *Porter Stemmer* automatikusan levágja a ragokat, de magyarban ez nem működik. A magyar BM25 csak akkor talál ragozatlan egyezést, ha előre lemmázott oszlopot indexelünk, vagy trigram keresést használunk (`aggód*`).
3. **Strong-kódok és a BM25:** A Strong-kódokat nem keverjük a szöveges BM25-be. A Strong TF-IDF egy teljesen független, előre kiszámított ritka mátrixfájl (`matrix.npz`), amely kizárólag a héber/görög párhuzamok keresésekor fut le.

---

## 9. Felhasználói keresési utak és szótári lefedettség

### 9.1. Hogyan kereshet a felhasználó az eredeti nyelvekben?
A rendszer két világos utat kínál:

1. **Konkrét szóra keresés (E9 Konkordancia):**
   * *Strong-számra:* `G26`, `H2617` $\to$ pontos SQL index.
   * *Lemmára:* `ἀγάπη`, `agape`, `חֶסֶד` $\to$ normalizált lemmakeresés.
   * *Transzliterációra:* `hesed`, `chesed`, `shalom` $\to$ fonetikus keresés.
   * *Felszíni alakra:* `ἠγάπησεν` $\to$ FTS5 teljes szöveges egyezés.
   * *Magyar/angol jelentésre:* *„irgalom”*, *„békesség”* $\to$ a `bge-m3` átnézi az angol szótári definíciókat és felajánlja a lehetséges Strong-számokat.
   * *Eredmény:* **KWIC nézet** (kiemelt szó az eredeti szövegben, párhuzamos magyar és angol fordítás, könyvenkénti előfordulási statisztika).

2. **Fogalmi keresés (Kérdés $\to$ Eredeti párhuzamok):**
   * A felhasználó magyarul kérdez (*„Ne aggódj, Isten gondot visel rád”*).
   * A `bge-m3` megtalálja a Filippi 4:6-ot.
   * A rendszer a `verse_id` hídon betölti a görög szöveget.
   * A Strong TF-IDF (és hébernél a BEREL) automatikusan kilistázza az eredeti nyelvű párhuzamokat.

### 9.2. Szótári lefedettség (Van minden szóhoz angol és magyar értelmezés?)
* **Angol (STEPBible TBESG/TBESH):** **100%-os lefedettség** (mind a 19 570 Strong-kódhoz tartozik rövid glossza és részletes teológiai definíció).
* **Magyar:** **Részleges (~68%-os lefedettség)**. A 19 570 szóból 13 324-hez készült leírás (kézi LLM fordítás a kulcsszavakhoz + statisztikai PMI szókinyerés a Károli Bibliából), míg **6 246 ritka szóhoz egyáltalán nincs magyar szöveg**.
* **Megoldás a gyakorlatban:** A szemantikai fogalomkeresés a 100%-os angol glosszákon fut (amelyet a `bge-m3` többnyelvűen kiválóan megtalál magyar kérdésekből is), a felületen pedig ahol elérhető, megjelenik a magyar értelmezés is.