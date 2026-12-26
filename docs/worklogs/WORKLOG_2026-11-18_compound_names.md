# 2026-11-18 — Compound names (Paddan-Arám) and the RK2011 lost hyphens

**Report:** "PaddanArámban — has no connection".

## Found
1. **RK2011 text lost hyphens.** The source file `gemini/data/raw/Hkarolirev2011-TW.ont` writes 51 compound names in 54 places without their hyphen: "PaddanArámban" (Gen 31:18), "KirjatJeárim", "TiglatPileszer".
   - The other five Hungarian translations have none.
   - A capital inside a Hungarian word is always such a lost hyphen; all 54 places were checked.
2. **Wrong Hungarian names for compounds.** Paddan-Arám was stored as "Arám" (some verses align only one part), and "TimnatSzerah" lost its hyphen; 22 names in all.
3. **The name finder split hyphenated words.** "Paddan-Arámban" became Paddan + Arám (= Syria) and gave a meaningless "pair" answer. "PaddanArámban" gave nothing.

## Changed
- `v2db/fix_rk2011_hyphens.py`:
  - Puts the hyphens back in RK2011 `verses.text` / `text_plain` and in the `verse_alignments` surfaces: 53 verses, 52 alignment rows.
  - Applied to `bible_v2_plan.sqlite`, the D1 mirror and the local D1. `bible_v2_int_compact.sqlite` (the source) is not modified.
  - Writes `remote_load/m18_rk2011_hyphens.sql` (105 UPDATE statements, in the Rust worktree) for the online D1.
  - Idempotent; `hu_forms` was rebuilt afterwards.
- `gemini/data/build_chunks.py`: the same fix at import, for future rebuilds.
- `graph/fix_compound_names.py`, 22 names (no model):
  - a capital inside → hyphen ("Baal-Perácim", "Timnat-Szerah");
  - else the hyphenated words of the entity's own verses, as the stem covering most forms ("Paddan-Arám", "Asterót-Karnaim", "Bét-Milló", "Kerijjót-Hecrón", "Rabbat-Ammón").
  - Synced to Neo4j.
  - Run order after a graph rebuild: hungarian_names → fix_names → fill_missing_names → fix_compound_names → sync_names_neo4j.
- `v2db/gen_rust_graph.py` rerun: `entity_prefix.rs` changed in 22 entries (3,908 names); the router data is unchanged.
- **Rust `graph_names.rs`:** a hyphenated query word is first tried as one name.
  - It matches by its joined form or by a compiled name longer than its first part; its parts are then skipped.
  - The joined forms are also fetched from D1.
  - Test added; 115 tests pass.

## Checked (local API)
- "PaddanArámban", "Paddan-Arámban", "paddan-aramban", "Paddan-Arám" → one name, Paddan-Arám.
- "Mi történt Paddan-Arámban?" → events answer.
- "Kirjat-Jeárim", "Tiglat-Pileszer" → one name each.
- "Dávid és Arám" is unchanged.

## Not fixed: known gaps
- **Paddan-Arám has no events.** Theographic gives no place to the births of Jacob's sons (Gen 29–30), so the events answer and the place page stay empty. The page shows only 13 verses and Arám as founder.
- **Jacob = Israel.** TIPNR's person `Israel@Gen.25.26-Rev` (Jákób/Izráel, 2,568 verses) also takes part in events of the nation or of everyone: "Creation of all things", "The Fall", "God curses Cain", "Ten Commandments Given". Jacob's event list is therefore wrong.
- **Compounds the Hungarian Bible translates as a phrase** keep a one-part name: Havvoth-jair → "Jáír", Mahaneh-dan → "Dán", Lo-ruhamah → "Hóseás", Maher-shalal-hash-baz → "Hamar".
- **Search index:** the contentless `verse_fts` rows and the Qdrant vectors of the 53 verses still hold the run-together words.
- **Online:** needs `m18_rk2011_hyphens.sql` and a `DATA_VERSION` bump, since cached verse texts would otherwise keep "PaddanArámban". Not deployed.

## Names not clickable in the Bible text

**Cause:**
- The reader links a word only if its machine alignment is at least 0.8 sure (`ALIGN_MIN_CONF`, `src/v2/verse.rs`).
- "Paddan-Arámban" is aligned right (H6307) in every verse, but at 0.55, so it was plain text.
- Across the six Hungarian translations, 9,455 name links like this were hidden: "Izmael", "Kédár" (1Chr 1:29), "Ráhelnek", "Jezábelt".

**Fix:** `v2db/confirm_name_links.py`.
- **Rule:** a machine link under 0.8 counts as confirmed when the verse names an entity with that Strong's number (graph `verse_entities`) and the word begins with that entity's Hungarian name (folded; the last letter may differ).
- **Effect:** such an entry becomes `[surface, strong, pos, "mn", 0.8]`, i.e. machine, confirmed by the name. It stays a machine link; the original confidence is dropped.
- **Applied** to the plan database, the D1 mirror and the local D1: 9,455 links in 8,088 verses. Idempotent.
- **Online SQL:** `remote_load/m19_name_links_NN.sql`, 8,088 UPDATE statements, 47 MB, git-ignored.
- **Spot check:** 25 random links, all correct. Many "Izráel" links point to the person Jacob/Israel where the nation is meant; that is the known merge, not this fix.

**Checked in the reader:** Gen 31:18 RK2011 "Paddan-Arámban" is a name link and opens Paddan-Arám.

**Rerun** after the alignments or the Hungarian names change, i.e. after `fix_compound_names.py`.

## Changelog page in the web app

- **New page** `/changelog` ("Változások" / "Changelog"), linked from the footer next to "Előzmények". The data is in `web/src/lib/changelog.ts`: one entry per day, Hungarian and English, newest first, with known gaps.
- **Content:** 18 Nov in detail, marked "local version, not online yet"; 17, 15 and 10 Nov in short, from the worklogs.
- **Checked** at phone size, dark mode: no horizontal scroll.
- **Updating:** add an entry at the top of `CHANGELOG` with each change readers can see.

## English descriptions in the name card

**Problem (phone, "Jakab és János"):** the list of people with the same name showed the English brief ("Son of Zebedee, one of the Twelve Apostles"). The API already sends `brief_hu`.

**Fix:**
- `NameCard.svelte` shows `brief_hu` in Hungarian.
- The hover titles in `GraphAnswerView` (tree and lists) do too.
- `EntityView` was already right.
- Changelog entry added.

**Checked** at phone size.

## People the Bible does not name ("father of Elizabeth")

**Report:** "Erzsébet", male, "father of Elizabeth", with Elizabeth's description ("Zakariás felesége és Keresztelő János anyja") and her Greek word; children "Éli felesége, Erzsébet".

**Cause:**
- TIPNR's described people (ids like `father_of_Elizabeth@Luk.1.5`) got as Hungarian name the word aligned in their verse, which is the other person's name.
- One brief was the other person's brief, word for word.
- TIPNR marks some relatives with "(?)" only in its description text, not in its relative columns, so the links looked certain.

**Fix:** `graph/fix_described_names.py`, no model.
- **Names:** 36 become "<the other person's Hungarian name> <role>": "Erzsébet apja", "Annás lánya", "Lót idősebb lánya", "Péter anyósa". Names made earlier by fill_missing_names are kept.
- **Brief:** 1 copied brief becomes "Father of Elizabeth; not named in the Bible." Its Hungarian goes to D1 `hu_en` (mirror, local D1, `remote_load/m20_described_briefs.sql`).
- **Uncertain links:** 51, wherever "(?)" follows a relative in the description. Examples: Heli's wife as a child of Elizabeth's father, Salome as Heli's wife's child, and Caleb's line in 1 Chronicles 2. Set in graph.sqlite and Neo4j.
- **Web:** `EntityView` hides the "original word" line for someone the Bible does not name (English name in lower case), since that word is the other person's name.

**Checked** at phone size: "Erzsébet apja", "Erzsébet apja; a Biblia nem nevezi meg.", children "Éli felesége?, Erzsébet", no Greek word. Changelog entry added.

**Run order after a graph rebuild:** hungarian_names → fix_names → fill_missing_names → fix_compound_names → fix_described_names → sync_names_neo4j.

## The Herod family: a diagram, names, and Josephus links

**Asked:** a whiteboard of which Herod is the wife or daughter of whom. Drawn inline: biblical names in purple, unnamed ones in grey, solid parent lines, dashed marriages.

**Wrong names found by a general check** (a person carrying a parent's or partner's Hungarian name):
- Herodias' daughter (Mt 14:6) was "Heródiás" → "Heródiás lánya".
- Ben-Hur, Ben-Deker, Ben-Abinadab, Ben-Geber were "Húr", "Deker", … → "Húr fia", etc. (the Hungarian Bibles translate: "Húr fia", 1 Kings 4:8–13).
- Lo-ruhamah was "Hóseás" → "Nincs irgalom" (RÚF, Hosea 1:6).
- Joses = "József" is right: the Hungarian Bibles call him so.
- Done in `graph/fix_described_names.py` (the Ben- rule plus two documented overrides).

**Josephus links:** `graph/add_josephus_links.py`, 9 links, each with its reference (Ant. 18.5.4, 19.9.1).
- Adds the person Aristobulus IV (`Aristobulus_IV@josephus`, 0 verses; Hungarian brief to D1 `hu_en`, `remote_load/m21_josephus.sql`).
- Marks every link `source = 'josephus'`.
- **API:** `entities.rs` and `graph_names.rs` return `nonbiblical`; the ancestors query returns `of_nonbiblical`.
- **Web:** "(nem bibliai)" after such a relative and in the tree.

**Checked:**
- "Agrippa ősei": Heródes · Agrippa apja / Arisztobulosz · Heródes apja (nem bibliai) / Heródes · Arisztobulosz apja (nem bibliai).
- Heródiás page: Szülők "Arisztobulosz (nem bibliai)", Gyermekek "Heródiás lánya".
- Tests pass; phone size, no horizontal scroll.

## 2026-11-19 — Search field wraps

- **Report:** a long question ran out of the one-line search field on the phone.
- **Fix:** `SearchBar.svelte` uses a text area that grows with its text (`rows=1`, height set from `scrollHeight` on input, on outside changes and on resize).
  - Enter still searches (also the phone keyboard's search key, `enterkeyhint="search"`).
  - A pasted line break becomes a space.
  - The × and "keres" buttons stay at the first line.
- **Checked** at phone size: a 70-character question takes 3 lines; Enter searched without a line break; × empties it (the empty field shows the whole placeholder on 2 lines at phone width; it used to be cut off). Changelog entry (2026-11-19) added.

## 2026-11-20 — Herod's page: same names, tribes, iOS layout

- **Report:** the iOS Heródes page ("Connections seems broken"): children "…, Fülöp, Fülöp" in a ragged right-aligned block, "Törzs, nép: Kánaán"; then the dictionary texts indented and too small.
- **Same names:** `entities.rs` `mark_same_names` adds `ref` (first verse, OSIS) to relatives whose name repeats in the list; `first_ref` maps the TIPNR id's book (STEP abbreviations, `STEP_BOOKS`) to OSIS. Web shows "Fülöp (Mt 14,3)" (`bookShort`), iOS "Fülöp (Máté 14,3)". Test `first_ref_from_tipnr_id`; 116 tests pass.
- **Tribes:** TIPNR's tribe column holds the land ruled for the Herods. `graph/add_josephus_links.py` now deletes Herod the Great → Canaan, Agrippa I → Canaan, Antipas → Ammon, Agrippa II → Italy (`DROP`), and adds Herod the Great → Edom with `source='josephus'` (Ant. 14.1.3). The groups query returns `nonbiblical`. Other NT tribe links checked: Judah, Levi, Augustus/Nero → Italy are fine; Aretas → Syria (he was Nabataean) left as a known gap.
- **iOS (`Panel.swift`):** relatives rows use `ViewThatFits`: one line when it fits, else the label above and the names from the left. `Expandable` is no longer a `DisclosureGroup` (it indents its content in a Form): a button row with a chevron, the content as full-width rows. Dictionary text `.callout` (was `.caption`), titles `.subheadline`.
- **Checked** in the iPhone 17 Pro simulator against the local API: Herod the Great "Gyermekek" stacked from the left with "(Máté 14,3)", "(Lukács 3,1)", "Törzs, nép: Edóm (nem bibliai)"; Antipas without Ammon; ISBE opens full width. Web: "Fülöp (Mt 14,3), Fülöp (Lk 3,1) | Edóm (nem bibliai)".
- **Online:** the Neo4j changes (4 deleted, 1 added link) still need the online graph load; the Worker and the app need deploying.

## 2026-11-20 — Same-name block boxed

- **Request:** the "N people with this name" block should be boxed like the graph answer, in a slightly different colour.
- **Web (`NameCard.svelte`):** `rounded-md bg-sky-50/70 px-4 py-3 dark:bg-sky-950/25` instead of the left border; the graph answer stays `bg-slate-50`.
- **iOS (`Search.swift` NameCard):** padding 14, rounded rectangle (12) filled blue at 7% (16% in dark mode, where 7% was nearly black), instead of the 1-pt line.
- **Checked:** "Jakab és János" in the simulator (dark) and the web at phone size (light).

## 2026-11-20 — Keyboard hides when a panel opens (iOS)

- **Report:** after a search the field kept focus; tapping "3 kapcsolódó prédikáció" opened the panel under the keyboard.
- **Fix:** `AppState.open` and `AppState.show` (every panel: sermons, settings, history, words, people) call `hideKeyboard()` (`resignFirstResponder` via `UIApplication.sendAction`, iOS only).
- **Checked** in the simulator: keyboard up after a search, tap the sermons button: the keyboard goes away and the list shows.

## 2026-11-20 — Sermon links marked external

- **Request:** sermon links should show that they open outside the app (iOS and web).
- **Web (`SermonRecommendations.svelte`, also used in the sermon panel):** lucide `ExternalLink` icon after the title, a `title` tooltip and a screen-reader text "(külső oldal, új lapon nyílik)".
- **iOS (`Panel.swift` SermonList):** SF Symbol `arrow.up.right.square` inline after the title; accessibility hint "Külső oldal, a böngészőben nyílik meg".
- **Checked:** "Miért engedi meg Isten a szenvedést?" in the simulator panel and on the web at phone size.

## 2026-11-20 — Related references overlapped "+ több vers" (iOS)

- **Report:** "Mi történt Bételben?": the second line of "Kapcsolódó: … Róma 7:12" lay on top of "+ több vers".
- **Cause:** `FlowLayout` (App.swift) measured the rows at the proposed width but placed them at `bounds.width`, which is the content's own (narrower) width; rewrapping there could start a line that the measured height did not include.
- **Fix:** `placeSubviews` wraps at `max(proposal.width, bounds.width)`, the width it measured at. FlowLayout also lays out the example chips and interlinear words, which get the same fix.
- **Checked** in the simulator: Hóseás 10:15 with "Róma 7:13" on a second line, the button below it.

## 2026-11-20 — Last DisclosureGroups replaced (iOS)

- **Report:** the event page ("Zebulon születése", "A bibliai szövegben (RÚF)") still started indented. The screenshot showed the old small text, so it came from a build without the `Expandable` change (nothing deployed yet); in the current build that section is full width.
- **Also replaced** the two remaining `DisclosureGroup`s in `Panel.swift` with `Expandable`: the word page's "N× · N versben" book list and the "Leírás (angol)" article fallback (text now `.callout`).
- **Checked** in the simulator: "Zebulon eseményei" → Zebulon születése: the passage text lines up with the section title.
