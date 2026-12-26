export interface ContextVerse {
  osis: string;
  ref: string;
  verse_num: number;
  text: string;
  text_plain?: string;
  is_target: boolean;
  words?: { surface: string; strong?: string | null; pos?: number | null; entity?: string | null }[];
}

export interface VerseContextResponse {
  target_osis: string;
  scope: 'verse' | 'window' | 'pericope';
  translation: string;
  title?: string;
  range?: { start: string; end: string; count: number } | null;
  verses: ContextVerse[];
}

export interface Verse {
  osis: string;
  ref: string;
  translation: string;
  text: string;
  text_plain: string;
  pericope_title?: string;
  words?: WordToken[];
}

export interface WordToken {
  pos: number;
  surface: string;
  surface_plain?: string;
  lemma?: string;
  strong?: string;
  morph?: string;
  translit?: string;
  gloss?: string;
  token_pos?: number | null;
  orig?: { surface: string; translit?: string } | null;
  en?: string;
  entity?: string | null; // the person/place this word names here (graph id)
  is_machine?: boolean;
  confidence?: number;
}

export interface WordDetails {
  strong: string;
  lemma: string;
  translit: string;
  pos: string;
  gloss_en: string;
  gloss_hu?: string;
  is_machine_hu?: boolean;
  gloss_hu_source?: 'llm' | 'aligned' | 'gemini' | 'name' | 'reviewed' | null;
  definition_en: string;
  descriptions?: SourcedDescription[];
  definition_hu?: string;
  /** The word at the place that was clicked. */
  here?: {
    osis: string;
    ref: string;
    surface: string;
    translit?: string;
    parsing: { code: string; hu: string; en: string };
    gloss?: string;
    translations: { id: string; label: string; text: string }[];
  } | null;
  /** How the translations render the word across the whole Bible: [word, count]. */
  renderings?: Record<string, [string, number][]>;
  /** The other Testament's words, joined through the Septuagint (Abbott-Smith's "in LXX for"). */
  equivalents?: WordEquivalent[];
  total_occurrences: number;
  total_verses: number;
  distribution_by_book: Record<string, number>;
}

export interface WordEquivalent {
  strong: string;
  lemma: string;
  translit: string;
  gloss_hu: string;
  gloss_en: string;
  occurrences: number;
  uncertain: boolean; // matched without vowel points, or the lemma has several dictionary entries
}

export interface WordOccurrence {
  osis: string;
  ref: string;
  translation: string;
  text: string;
  identical_form: boolean;
  similarity_rank: number;
  similarity_score?: number;
}

export interface SearchHit {
  verse: Verse;
  score: number;
  rank: number;
  rrf_breakdown?: {
    verse_score: number;
    window_score: number;
    pericope_score: number;
    verse_rank?: number;
    window_rank?: number;
    pericope_rank?: number;
  };
  vector_cosine?: number;
  pericope_id?: number;
  pericope_title?: string;
}

export interface PassageVerse {
  osis: string;
  ref: string;
  verse_num: number;
  text: string;
  text_plain?: string;
  is_hit: boolean;
  gap_before: boolean; // verses were left out between the previous shown verse and this one
  words: { surface: string; strong?: string | null; pos?: number | null; entity?: string | null }[];
}

/** One reading result: a verse, a verse with its neighbours, or a whole section. */
export interface Passage {
  rank: number;
  view: 'verse' | 'window' | 'pericope';
  title?: string | null;
  ref: string;
  translation: string;
  anchor_osis: string;
  total_verses: number;
  truncated: boolean;
  score: number;
  vector_cosine?: number;
  best_level?: string;
  ranks?: Record<string, number>;
  hit_count: number;
  match?: 'reference' | 'heading';
  verses: PassageVerse[];
}

export interface SearchDebug {
  embed_time_ms: number;
  qdrant_time_ms: number;
  d1_time_ms: number;
  cpu_time_ms: number | null; // null on the Rust Worker (not measurable there)
  dimensions: number;
  retrieval_counts: {
    verse: number;
    window: number;
    pericope: number;
  };
  embedder?: string;
  fusion_weights?: { verse: number; window: number; pericope: number };
}

/** A dictionary text about a person, place or word, with where it comes from. */
export interface SourcedDescription {
  source: string; // 'easton' | 'tipnr' | ...
  lang: string;
  title: string;
  text: string;
  note: string;
  url?: string | null; // page address, for Wikipedia texts
  text_hu?: string | null; // machine translation (GPT-6.1 Sol), when done
  title_hu?: string | null;
}

export interface NamedPassage {
  id: string;
  name: string;
  score: number;
  ranges: { start: string; end: string; verses: number; ref: string }[];
}

// A sermon whose text is close to the question (only above a high similarity bar).
export interface SermonRecommendation {
  sermon_id: string;
  author: string | null;
  title: string | null;
  date: string | null;
  url: string | null;
  lang: string | null;
  series: string | null;
  bible_references: string[];
  machine_translated: boolean;
  snippet: string;
  score: number;
  matching_chunks: number;
}

export interface SearchResponse {
  query: string;
  route: 'vector' | 'concordance' | 'lexicon' | 'reference';
  route_reason: string;
  model: string;
  lang: 'hu' | 'en';
  hits: SearchHit[];
  passages?: Passage[];
  named_passages?: NamedPassage[];
  sermon_recommendations?: SermonRecommendation[];
  total_hits: number;
  debug?: SearchDebug;
}

export interface SearchRequest {
  q: string;
  lang?: 'hu' | 'en';
  fusion?: {
    verse_weight: number;
    window_weight: number;
    pericope_weight: number;
  };
  debug?: boolean;
}

export interface EvalQuestion {
  id: number;
  lang: 'hu' | 'en';
  query: string;
  category: string;
  difficulty: string;
  scope: 'narrow' | 'broad' | 'parallel';
  expected_verses: string[];
  related_verses: string[];
  parallel_groups?: Record<string, string[]>;
  status: 'pending' | 'approved' | 'edited' | 'rejected';
  note?: string;
}

export interface EvalJudgment {
  question_id: number;
  run_id: string;
  verse_osis: string;
  rating: 'primary' | 'related' | 'not_relevant';
  note?: string;
  source: 'official' | 'own' | 'user';
  timestamp: string;
}

export interface EvalRunMetrics {
  recall_at_10: number;
  primary_hit_at_5: number;
  hit_rate_at_5: number;
  mrr: number;
  group_coverage_at_10: number;
}

export interface EvalRun {
  id: string;
  name: string;
  model: string;
  fusion: string;
  date: string;
  metrics: EvalRunMetrics;
  category_metrics?: Record<string, EvalRunMetrics>;
}

export interface UserSearchRecord {
  id: string;
  timestamp: string;
  query: string;
  lang: 'hu' | 'en';
  results: {
    osis: string;
    ref: string;
    text: string;
    judgment?: 'primary' | 'related' | 'not_relevant';
  }[];
  expected_custom?: string[];
  notes?: string;
}

/** A passage the graph links to (OpenBible cross-references, ranked by votes). */
export interface RelatedPassage {
  osis: string;
  to_end?: string | null;
  ref: string;
  votes: number;
  links: number;
  section?: string | null;
  verses: PassageVerse[];
}

export interface EntityRef {
  id: string;
  name_hu?: string | null;
  name_en: string;
  inferred?: boolean | null;
  uncertain?: boolean;
  /** the link is known from Josephus, not from the Bible */
  nonbiblical?: boolean | null;
  ref?: string; // first verse (OSIS), only when the list has another relative of the same name
}

export interface EntityEvent {
  id: string;
  name_en: string;
  name_hu?: string | null; // machine translation of the English title
  start_year?: number | null;
  places?: EntityRef[];
}

/** A person, place, group or event from the knowledge graph. */
export interface EntityDetails {
  id: string;
  kind: 'person' | 'place' | 'group' | 'event' | 'being' | 'other';
  name_en: string;
  name_hu?: string | null;
  gender?: string | null;
  brief?: string | null;
  brief_hu?: string | null;
  summary?: string | null;
  article?: string | null;
  descriptions?: SourcedDescription[];
  lat?: number | null;
  lon?: number | null;
  start_year?: number | null;
  inferred?: boolean | null;
  parents: EntityRef[];
  children: EntityRef[];
  siblings: EntityRef[];
  partners: EntityRef[];
  ancestors: EntityRef[];
  groups: EntityRef[];
  founders: EntityRef[];
  founded: EntityRef[];
  events: EntityEvent[];
  events_here: EntityEvent[];
  participants: EntityRef[];
  places: EntityRef[];
  part_of: EntityEvent[];
  parts: EntityEvent[];
  members: EntityRef[];
  member_count: number;
  words: { strong: string; lemma: string }[];
  verse_count: number;
  verses: { osis: string; ref: string; text: string; is_here: boolean }[];
  source_note: string;
}

/** A name found in the search query and the people/places it can mean (commonest first). */
export interface NameMatch {
  word: string;
  match: 'form' | 'prefix';
  more: number;
  candidates: {
    id: string;
    kind: EntityDetails['kind'];
    name_hu?: string | null;
    name_en: string;
    brief?: string | null;
  brief_hu?: string | null;
    verse_count: number;
    first_ref?: string | null;
    share?: number | null;
  }[];
}

/** A person/place as the graph answer lists it. */
export interface GraphPerson extends EntityRef {
  kind?: EntityDetails['kind'];
  gender?: string | null;
  brief?: string | null;
  brief_hu?: string | null;
  verse_count?: number;
  start_year?: number | null;
  generation?: number;
  places?: EntityRef[];
  /** ancestors: the children of this person inside the tree (the subject or another ancestor) */
  of?: string[];
  /** ancestors: those of `of` whose link to this person the source marks as uncertain ("?") */
  of_uncertain?: string[];
  /** ancestors: those of `of` whose link to this person comes from Josephus, not the Bible */
  of_nonbiblical?: string[];
  /** no name in the sources: name_hu is a description ("Erzsébet apja") */
  described?: boolean;
  inferred?: boolean | null;
  uncertain?: boolean | null;
  nonbiblical?: boolean | null;
  /** unnamed ancestors: the source's note on why the person is assumed (and its translation) */
  summary?: string | null;
  summary_hu?: string | null;
}

/** An exact answer from the graph: a relation of one person/place, or two names together. */
export type GraphAnswer =
  | {
      type: 'relation';
      rel: string;
      title?: [string, string] | null;
      subject: GraphPerson;
      items: GraphPerson[];
    }
  | {
      type: 'pair';
      asked: string;
      a: GraphPerson;
      b: GraphPerson;
      verse_count: number;
      verses: { osis: string; ref: string; text: string }[];
      path?: { entity: GraphPerson; as: string | null }[] | null;
    };
