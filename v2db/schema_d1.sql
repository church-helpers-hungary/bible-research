-- Variant B: same data, tuned for D1's billing.
--  * WITHOUT ROWID: the primary key *is* the table, so no hidden autoindex
--    and 1 row written per insert instead of 2.
--  * verses keyed by (translation_id, book, chapter, verse): the API parses
--    "John.3.16" into its parts, and a chapter or a range is a PK range scan
--    (no extra index, rows read == rows returned).
--  * lexicon gets the two lookup indexes /v2/lexicon/lookup needs (lemma,
--    transliteration); without them every lookup scans 19,570 rows.

CREATE TABLE translations (id TEXT PRIMARY KEY, lang TEXT, name TEXT, license TEXT, has_words INTEGER) WITHOUT ROWID;
CREATE TABLE books (osis TEXT PRIMARY KEY, ord INTEGER, testament TEXT, name_hu TEXT, name_en TEXT) WITHOUT ROWID;
CREATE TABLE verses (
  translation_id TEXT NOT NULL, book TEXT NOT NULL, chapter INTEGER NOT NULL, verse INTEGER NOT NULL,
  text TEXT,
  text_plain TEXT,          -- NULL when identical to text (English)
  PRIMARY KEY (translation_id, book, chapter, verse)) WITHOUT ROWID;
CREATE TABLE verse_map (translation_id TEXT NOT NULL, native_ref TEXT NOT NULL, osis_id TEXT,
  PRIMARY KEY (translation_id, native_ref)) WITHOUT ROWID;
CREATE TABLE headings (translation_id TEXT NOT NULL, osis_start TEXT NOT NULL, osis_end TEXT, title TEXT,
  PRIMARY KEY (translation_id, osis_start)) WITHOUT ROWID;

CREATE TABLE verse_tokens (osis_id TEXT PRIMARY KEY, lang TEXT, tokens TEXT) WITHOUT ROWID;
CREATE TABLE strong_index (strong TEXT PRIMARY KEY, occurrences INTEGER, verse_count INTEGER,
  by_book TEXT, hits TEXT) WITHOUT ROWID;
CREATE TABLE lexicon (strong TEXT PRIMARY KEY, lemma TEXT, translit TEXT, translit_alt TEXT,
  gloss_en TEXT, def_en TEXT, gloss_hu TEXT, gloss_hu_source TEXT,
  lemma_plain TEXT) WITHOUT ROWID;
CREATE INDEX idx_lexicon_lemma ON lexicon(lemma_plain);
CREATE INDEX idx_lexicon_translit ON lexicon(translit_alt);
CREATE TABLE verse_alignments (translation_id TEXT NOT NULL, osis_id TEXT NOT NULL, words TEXT,
  PRIMARY KEY (translation_id, osis_id)) WITHOUT ROWID;
CREATE TABLE verse_terms (osis_id TEXT PRIMARY KEY, terms TEXT) WITHOUT ROWID;

CREATE TABLE eval_questions (id TEXT PRIMARY KEY, lang TEXT, tag TEXT, category TEXT,
  question TEXT, expected TEXT, primary_verses TEXT, answer_groups TEXT, status TEXT) WITHOUT ROWID;
CREATE TABLE eval_runs (run_id TEXT PRIMARY KEY, created_at TEXT, model TEXT, config TEXT) WITHOUT ROWID;
CREATE TABLE eval_judgments (run_id TEXT NOT NULL, question_id TEXT NOT NULL, osis_id TEXT NOT NULL, rank INTEGER,
  verdict TEXT, note TEXT, judged_at TEXT,
  PRIMARY KEY (run_id, question_id, osis_id)) WITHOUT ROWID;
