-- Variant C (recommended): integer keys for the large tables, WITHOUT ROWID
-- only for the small ones.
--
--  * Large JSON rows (verse_tokens, verse_alignments, strong_index) are a poor
--    fit for WITHOUT ROWID: SQLite stores those rows in index-style pages,
--    which spill anything over ~1 KB into overflow pages (variant B grew from
--    267 to 340 MB). An INTEGER PRIMARY KEY is the rowid itself: no hidden
--    autoindex, 1 D1 row written per insert, compact table pages.
--  * Verse id  = book_ord * 1,000,000 + chapter * 1,000 + verse  (John.3.16 = 43003016)
--    Row id    = translation_ord * 100,000,000 + verse id      (verses, verse_alignments)
--    Strong id = 1,000,000 + n for Greek, 2,000,000 + n for Hebrew   (G26 = 1000026)
--    A chapter or a passage is a single PK range: id BETWEEN x AND y.
--  * The API converts OSIS <-> id; the OSIS string is not stored per row.

CREATE TABLE translations (id TEXT PRIMARY KEY, ord INTEGER, lang TEXT, name TEXT, license TEXT, has_words INTEGER) WITHOUT ROWID;
CREATE TABLE books (osis TEXT PRIMARY KEY, ord INTEGER, testament TEXT, name_hu TEXT, name_en TEXT) WITHOUT ROWID;
CREATE TABLE verses (id INTEGER PRIMARY KEY, text TEXT, text_plain TEXT);           -- text_plain NULL when identical
CREATE TABLE verse_map (translation_id TEXT NOT NULL, native_ref TEXT NOT NULL, osis_id TEXT,
  PRIMARY KEY (translation_id, native_ref)) WITHOUT ROWID;
CREATE TABLE headings (translation_id TEXT NOT NULL, osis_start TEXT NOT NULL, osis_end TEXT, title TEXT,
  PRIMARY KEY (translation_id, osis_start)) WITHOUT ROWID;

CREATE TABLE verse_tokens (id INTEGER PRIMARY KEY, lang TEXT, tokens TEXT);
CREATE TABLE strong_index (id INTEGER PRIMARY KEY, strong TEXT, occurrences INTEGER, verse_count INTEGER,
  by_book TEXT, hits TEXT);
CREATE TABLE lexicon (id INTEGER PRIMARY KEY, strong TEXT, lemma TEXT, translit TEXT, translit_alt TEXT,
  gloss_en TEXT, def_en TEXT, gloss_hu TEXT, gloss_hu_source TEXT, lemma_plain TEXT);
CREATE INDEX idx_lexicon_lemma ON lexicon(lemma_plain);
CREATE INDEX idx_lexicon_translit ON lexicon(translit_alt);
CREATE TABLE verse_alignments (id INTEGER PRIMARY KEY, words TEXT);
CREATE TABLE verse_terms (id INTEGER PRIMARY KEY, terms TEXT);

CREATE TABLE eval_questions (id TEXT PRIMARY KEY, lang TEXT, tag TEXT, category TEXT,
  question TEXT, expected TEXT, primary_verses TEXT, answer_groups TEXT, status TEXT) WITHOUT ROWID;
CREATE TABLE eval_runs (run_id TEXT PRIMARY KEY, created_at TEXT, model TEXT, config TEXT) WITHOUT ROWID;
CREATE TABLE eval_judgments (run_id TEXT NOT NULL, question_id TEXT NOT NULL, osis_id TEXT NOT NULL, rank INTEGER,
  verdict TEXT, note TEXT, judged_at TEXT,
  PRIMARY KEY (run_id, question_id, osis_id)) WITHOUT ROWID;
