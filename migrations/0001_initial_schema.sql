-- Bible API v2: Initial Schema
-- Uses native INTEGER PRIMARY KEY rowids for compact storage and 1-write-per-row D1 billing.
-- Verified footprint: ~170 MB total (comfortably under Cloudflare D1 500 MB per-database ceiling).

CREATE TABLE translations (
  id TEXT PRIMARY KEY,
  ord INTEGER NOT NULL,
  lang TEXT NOT NULL,
  name TEXT NOT NULL,
  license TEXT,
  has_words INTEGER DEFAULT 0
) WITHOUT ROWID;

CREATE TABLE books (
  osis TEXT PRIMARY KEY,
  ord INTEGER NOT NULL,
  testament TEXT NOT NULL,
  name_hu TEXT NOT NULL,
  name_en TEXT NOT NULL
) WITHOUT ROWID;

-- verses.id = translation_ord * 100_000_000 + (book_ord * 1_000_000 + chapter * 1_000 + verse)
-- Example: John.3.16 in RK2011 (trans 2, book 43) = 243003016
CREATE TABLE verses (
  id INTEGER PRIMARY KEY,
  text TEXT NOT NULL,
  text_plain TEXT
);

CREATE TABLE verse_map (
  translation_id TEXT NOT NULL,
  native_ref TEXT NOT NULL,
  osis_id TEXT NOT NULL,
  PRIMARY KEY (translation_id, native_ref)
) WITHOUT ROWID;

CREATE TABLE headings (
  translation_id TEXT NOT NULL,
  osis_start TEXT NOT NULL,
  osis_end TEXT,
  title TEXT NOT NULL,
  PRIMARY KEY (translation_id, osis_start)
) WITHOUT ROWID;

-- Original language tokens per verse (osis_id mapped to integer: book_ord * 1_000_000 + c * 1_000 + v)
-- tokens: positional array [[pos, surface, surface_plain, lemma, strong, morph, translit, gloss], ...]
CREATE TABLE verse_tokens (
  id INTEGER PRIMARY KEY,
  lang TEXT NOT NULL,
  tokens TEXT NOT NULL
);

-- Concordance: Strong id = (1 for G, 2 for H) * 1_000_000 + number. Example: G26 -> 1000026
CREATE TABLE strong_index (
  id INTEGER PRIMARY KEY,
  strong TEXT NOT NULL,
  occurrences INTEGER NOT NULL,
  verse_count INTEGER NOT NULL,
  by_book TEXT NOT NULL,
  hits TEXT NOT NULL
);

-- Lexicon: 19,570 entries (STEPBible TBESG/TBESH + machine Hungarian glosses)
CREATE TABLE lexicon (
  id INTEGER PRIMARY KEY,
  strong TEXT NOT NULL,
  lemma TEXT NOT NULL,
  translit TEXT,
  translit_alt TEXT,
  gloss_en TEXT,
  def_en TEXT,
  gloss_hu TEXT,
  gloss_hu_source TEXT,
  lemma_plain TEXT
);
CREATE INDEX idx_lexicon_lemma ON lexicon(lemma_plain);
CREATE INDEX idx_lexicon_translit ON lexicon(translit_alt);

-- Translation words -> Original words
-- id = translation_ord * 100_000_000 + verse_id
CREATE TABLE verse_alignments (
  id INTEGER PRIMARY KEY,
  words TEXT NOT NULL
);

-- Original-language Strong's TF-IDF per verse (for similar occurrences)
CREATE TABLE verse_terms (
  id INTEGER PRIMARY KEY,
  terms TEXT NOT NULL
);

-- Evaluation questions, runs, and judgments
CREATE TABLE eval_questions (
  id TEXT PRIMARY KEY,
  lang TEXT NOT NULL,
  tag TEXT,
  category TEXT,
  question TEXT NOT NULL,
  expected TEXT,
  primary_verses TEXT,
  answer_groups TEXT,
  status TEXT
) WITHOUT ROWID;

CREATE TABLE eval_runs (
  run_id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  model TEXT NOT NULL,
  config TEXT NOT NULL
) WITHOUT ROWID;

CREATE TABLE eval_judgments (
  run_id TEXT NOT NULL,
  question_id TEXT NOT NULL,
  osis_id TEXT NOT NULL,
  rank INTEGER NOT NULL,
  verdict TEXT NOT NULL,
  note TEXT,
  judged_at TEXT NOT NULL,
  PRIMARY KEY (run_id, question_id, osis_id)
) WITHOUT ROWID;
