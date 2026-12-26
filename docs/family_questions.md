# Family questions and the family tree

How the search answers questions like "Jézus testvérei", "Kivel házasodott össze Boáz?" or "Jézus családfája". It also records what changed on 2026-11-18 and what is still wrong.

- **Code:**
  - Rust API: `src/v2/graph_names.rs`, `src/v2/accents.rs`.
  - Web: `web/src/lib/components/GraphAnswerView.svelte`.
- **Data:** the Neo4j graph (STEPBible TIPNR + Theographic), D1 `name_forms` and `hu_forms`.

## How a question is answered

1. **Names.** The query's words are looked up in D1 `name_forms`.
   - The other language's forms are checked too ("Isaac" in Hungarian mode).
   - A word that is no name form and no word of the Hungarian Bibles may be a typo of one of the 3,908 graph names ("Jezsus" → Jézus).
2. **Accents.** A Hungarian word typed without accents is restored from D1 `hu_forms` ("Jezus testverei" → "Jézus testvérei").
   - Forms the Bibles lack are rebuilt from the stem plus the case ending ("oseirol" → "őseiről").
   - The restored text is what gets embedded, for the router and for the passage search.
3. **Relation.** Steps are tried in this order:
   - the exact family word (about 100 dictionary words plus possessives, in `REL_WORDS`);
   - the same Hungarian stem ("testvéreiről");
   - a typo of a family word;
   - by meaning: the question with the name replaced by "X" is compared with `pipeline/router/relation_examples.json`. It needs a margin of ≥ 0.05 over "none".
   - The answer says which step found it: `answer.by` = word / stem / typo / meaning.
4. **Answer.**
   - Relatives come from the graph (CHILD_OF, PARTNER_OF, SIBLING_OF).
   - For ancestors, each person carries `of`: their children inside the tree.
   - A relation answer is held back only when the router is sure (margin ≥ 0.1) that the query is a topic, word study or events question.
5. **Tree (web).**
   - One row per person, with the mother on the same row: "Jójákin · Sealtiél apja · anyja: Nehustá". The father is the next row.
   - The father's line is one straight column with no indent, so there are no "steps" for every king whose mother is named.
   - A mother whose own parents are known has a folded branch, "▸ ősei (n)". Opened, it shows one step in: the mother, then her father's line ("Ataljá · anyja: Jezábel", "Aháb", "Omri").
   - A branch that reaches the father's line stops there with "lásd a fő ágon". Luke's line through Mary meets Matthew's at David; Leah's line meets at Terah.
   - A run of unnamed ancestors is one row with the source's reason (see below).
   - The first 4 generations are shown, then "mutasd mind".

## What changed in the family tree

**2026-11-18 morning** (family tree, typos, other wordings):
- The tree view itself was built.
- More family words; typos of family words and of names.
- Ancestors got `of`.
- Unnamed and described people got readable names at answer time (`name_described`):
  - "father of Elizabeth" → "Erzsébet apja"; "wife of Heli" → "Éli felesége".
  - "Unnamed#9" → "Jákób apja". A chain of unnamed parents took its child's new name: "Jákób apja apja", …

**2026-11-18 afternoon:** the tree code did not change, but the data under it did.
- `pipeline/translate-api/fill_missing_names.py` gave the 221 entities without a Hungarian name one in the graph, including the 13 "Unnamed#N":
  - "Jákób apja" or "Mattán fia" when a family link was known;
  - otherwise "névtelen".
- `name_described` only names people who have no `name_hu`. So it now skips them, and the stored names show instead.
- That produced the screen of 2026-11-18 13:05 for "Jezus csaladfa":
  - "Jákób apja · Jákób apja" (the name repeats the role);
  - seven rows of "névtelen · névtelen apja";
  - "Mattán fia · névtelen apja", then "Mattán · Mattán fia apja".
- The morning version was not better for this stretch: it read "Jákób apja apja apja …" nine times.

**2026-11-18, 13:21 screenshot:** the indent stepped in at every king from Jójákin to David, because a level was added whenever a person had both parents in the data. The mothers themselves were printed only after the whole father line, far below. Replaced by the layout above: flat father line, mother on her child's row, foldable mother branches.

**2026-11-18, after the 13:05 screenshot:** the tree folds a run of unnamed ancestors into one explained row (see Tree display below). The people stay in the data and in the tree.

## Known gaps

### Graph data
- **Nine unnamed generations between Jacob and Matthan (Mt 1:15)** are an inference of the source, not an error.
  - Matthew 1:13–16 has 10 generations from Zerubbabel to Joseph; Luke 3:23–27 has 19 for the same span.
  - "Fia volt" can mean descendant, and Matthew shortens his list elsewhere: 1:8 leaves out three kings.
  - So TIPNR adds 9 unnamed men between Matthan and Jacob; their summary reads "inferred from the number of generations in Luke 3".
  - The Bible names none of them. They are kept on purpose: the user wants to see what the Bible does not tell.
  - Likewise, 4 unnamed priests stand between Ithamar and Eli, inferred from 1Ki 2:27.
  - "Jézus ősei" counts 148 people, 9 of them unnamed.
- **Uncertain links** ("?" in TIPNR, `uncertain` on CHILD_OF) are shown in the tree as "Name?" plus "(bizonytalan)". The line follows a sure parent where one exists. In Jesus' tree:
  - **Naamá as Shem's mother** (and Noah's wife): a later Jewish tradition, not the Bible. Through her, Cain's line (Lámek, Metúsáél, Mehújáél, Irád, Énók, Kain) enters the tree as her folded branch.
  - **Sealtiél as Pedájá's father, and Jójákin as Sealtiél's father.** Matthew 1:12 makes Sealtiél Zerubbabel's father; 1 Chronicles 3:17–19 makes Zerubbabel the son of Pedájá, Sealtiél's brother. The source links them with "?".
- **Kénán between Arpaksad and Selah** comes from Luke 3:36 only; Genesis 11:12 has no Kénán there. It is correct for Luke, but the tree does not say that the two books differ.
- **Luke's line (Heli) is attached to Mary**, the traditional reading: Heli is Mary's father. Joseph has one father, Jacob. A reader who expects Luke 3:23 "son of Heli" on Joseph will not find it.
- **Jacob is merged with the nation Israel.** TIPNR's person "Izráel" (`Israel@Gen.25.26-Rev`) is Jacob, but he also takes part in "Creation of all things", "The Fall", "God curses Cain" and "Ten Commandments Given". His event list is wrong. The family links are right.
- **Fixed 2026-11-18: described people** ("father of Elizabeth", "daughter of Annas", "a wife of Peter"; 36) carried the other person's name ("Erzsébet", "Kajafás", "Péter"). They are now "Erzsébet apja", "Annás lánya", "Péter felesége" (`pipeline/graph/fix_described_names.py`). Links that TIPNR marks with "(?)" only in its description text are now uncertain (51), e.g. Heli's wife as a daughter of Elizabeth's father, and Salome as her daughter.
- **Model-filled names.** 184 of the 221 filled names come from GPT-6.1 Sol and are not reviewed.
  - Some are descriptions or common words: "király" (Hammelech), "völgy" (Mortar), "Móáb két bajnoka" (Ariel).
  - They are kept out of the compiled name list (`ENTITY_PREFIX`), so they never match a query word.
  - They are listed in `graph.sqlite` table `name_fills`, column `how` = fill_model / fill_rule / fill_fixed.

- **Links from outside the Bible** (added 2026-11-18, `pipeline/graph/add_josephus_links.py`): the Herod family from Josephus.
  - **Links:** Aristobulus IV (new person, no verses) as the father of Herodias and Agrippa I and the son of Herod the Great; Agrippa II, Bernice and Drusilla as Agrippa I's children; Salome married to Philip the tetrarch.
  - **How they are stored and shown:** `source = 'josephus'` on the link; the API returns `nonbiblical` / `of_nonbiblical`, and the web shows "(nem bibliai)".
  - **Gap:** the answer box's source line still names only STEPBible and Theographic.

### Tree display
- **Fixed on 2026-11-18 afternoon:** a run of unnamed ancestors is one row, "9 névtelen nemzedék · Jákób ősei". Under it: "A Biblia nem nevezi meg őket" plus the source's reason, from `summary_hu`.
  - The next named person reads "Mattán · Jákób őse", not "apja".
  - The API sends `summary` only for "Unnamed" ancestors.
- The ancestor count still includes the unnamed people.
- Fixed: the ancestors query stopped at 60 generations, so the line ended at Héber. It now goes to 100 (Jézus → Ádám is 74; 171 people, 0.2–0.4 s).
- **Disputed data:** David's mother is given as Náhás, from 2 Sam 17:25 ("daughter of Nahash"), a verse read in different ways.
- The stored names of unnamed people ("névtelen", "Jákób apja") still show outside the tree: in the side panel and in other lists.

### Question understanding
Measured with `pipeline/router/measure_relations.py` on `pipeline/router/relation_tests.json`. Result: 52/56 Hungarian queries with or without accents, 12/14 English, and 1 false box in 37 negatives.
- **Not recognised:** "Ki nemzette Izsákot?", "Ki szülte Sámuelt?", "Kitől származik Jézus?" (no family word, and too close to "none" by meaning).
- **Reversed questions:** "Kinek a fia volt Salamon?" answers Salamon's sons, not his father.
- **"Jesus' family tree"** answers father, not ancestors.
- **One false box:** "Jesus and marriage" shows a spouse box.
- **The name card shows the word as typed** ("Jezsus"), not the corrected name.

### Online (not deployed)
- **Nothing is committed or deployed.**
- **The online D1 lacks `hu_forms`** (migration 0009 and `pipeline/scripts/v2_remote_load_sql.py --set m17`). Until then, online queries are not accent-restored. The code logs the missing table and goes on.
- **Neo4j already has the filled names**, because it is shared by local and online.
