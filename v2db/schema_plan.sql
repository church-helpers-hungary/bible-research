-- Variant A: the schema exactly as written in the plan
-- ("Plan Bible search beta (beta.nyiregyhazimetodista.hu + API v2).md").
-- Ordinary rowid tables, so every TEXT primary key gets a hidden
-- sqlite_autoindex -> D1 counts 2 rows written per insert.

CREATE TABLE translations (id TEXT PRIMARY KEY, lang TEXT, name TEXT, license TEXT, has_words INTEGER);
CREATE TABLE books (osis TEXT PRIMARY KEY, ord INTEGER, testament TEXT, name_hu TEXT, name_en TEXT);
CREATE TABLE verses (
  translation_id TEXT, osis_id TEXT, book TEXT, chapter INTEGER, verse INTEGER,
  text TEXT,
  text_plain TEXT,
  PRIMARY KEY (translation_id, osis_id));
CREATE TABLE verse_map (translation_id TEXT, native_ref TEXT, osis_id TEXT);
CREATE TABLE headings (translation_id TEXT, osis_start TEXT, osis_end TEXT, title TEXT);

CREATE TABLE verse_tokens (osis_id TEXT PRIMARY KEY, lang TEXT, tokens TEXT);
CREATE TABLE strong_index (strong TEXT PRIMARY KEY, occurrences INTEGER, verse_count INTEGER,
  by_book TEXT, hits TEXT);
CREATE TABLE lexicon (strong TEXT PRIMARY KEY, lemma TEXT, translit TEXT, translit_alt TEXT,
  gloss_en TEXT, def_en TEXT, gloss_hu TEXT, gloss_hu_source TEXT);
CREATE TABLE verse_alignments (translation_id TEXT, osis_id TEXT, words TEXT,
  PRIMARY KEY (translation_id, osis_id));
CREATE TABLE verse_terms (osis_id TEXT PRIMARY KEY, terms TEXT);

CREATE TABLE eval_questions (id TEXT PRIMARY KEY, lang TEXT, tag TEXT, category TEXT,
  question TEXT, expected TEXT, primary_verses TEXT, answer_groups TEXT, status TEXT);
CREATE TABLE eval_runs (run_id TEXT PRIMARY KEY, created_at TEXT, model TEXT, config TEXT);
CREATE TABLE eval_judgments (run_id TEXT, question_id TEXT, osis_id TEXT, rank INTEGER,
  verdict TEXT, note TEXT, judged_at TEXT);
