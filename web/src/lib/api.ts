import type {
  GraphPerson,
  SearchRequest,
  SearchResponse,
  WordDetails,
  WordOccurrence,
  EvalQuestion,
  Verse,
  VerseContextResponse,
  RelatedPassage,
  EntityDetails,
  NameMatch,
  GraphAnswer
} from './types';
import evalQuestionsData from './data/eval_questions.json';
import booksData from './data/books.json';

const API_BASE = import.meta.env.VITE_API_BASE || '/v2';

export const BOOKS = booksData;
// The 198 reviewed benchmark questions (same rows as eval_questions in the database).
export const EVAL_QUESTIONS: EvalQuestion[] = evalQuestionsData as EvalQuestion[];

/** Thrown when the API cannot be reached or answers with an error. Nothing is ever made up in its place. */
export class ApiError extends Error {
  constructor(message: string, public status?: number) {
    super(message);
    this.name = 'ApiError';
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, init);
  } catch (e) {
    throw new ApiError('A szolgáltatás nem érhető el. / The service is unreachable.');
  }
  if (!res.ok) {
    let detail = '';
    try {
      detail = (await res.json())?.error || '';
    } catch (e) {
      /* no JSON body */
    }
    throw new ApiError(detail || `A szolgáltatás hibát jelzett (HTTP ${res.status}).`, res.status);
  }
  return (await res.json()) as T;
}

/** Which route the API will take for a query. Mirrors the API's own rule: a Strong's number anywhere
 *  in the query means the concordance, everything else is a vector search. */
export function detectQueryRoute(query: string): { route: 'vector' | 'lexicon'; reason: string; strongId?: string } {
  const m = query.match(/\b([GH]\d{1,5})\b/i);
  if (m) {
    const id = m[1].toUpperCase();
    return { route: 'lexicon', reason: `Strong-szám (${id}) → konkordancia`, strongId: id };
  }
  return { route: 'vector', reason: 'Természetes nyelvű kérdés → vektoros keresés (vers + ablak + perikópa)' };
}

// The sliders store { verse, window, pericope }; the API reads { verse_weight, window_weight, pericope_weight }.
function fusionForApi(f: any) {
  return {
    verse_weight: f?.verse_weight ?? f?.verse ?? 0.5,
    window_weight: f?.window_weight ?? f?.window ?? 0.25,
    pericope_weight: f?.pericope_weight ?? f?.pericope ?? 0.25
  };
}

export function search(req: SearchRequest): Promise<SearchResponse> {
  return request<SearchResponse>('/search', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ q: req.q, lang: req.lang || 'hu', fusion: fusionForApi(req.fusion) })
  });
}

export function getVerseWords(osis: string, translation = 'rk2011'): Promise<Verse> {
  return request<Verse>(`/verses/${osis}/words?translation=${translation}`);
}

// The interlinear view asks for every verse on screen (a whole chapter in the reader): cached, and
// at most 6 requests in flight so a long chapter does not flood the API.
const wordsCache = new Map<string, Promise<Verse>>();
let inFlight = 0;
const waiting: (() => void)[] = [];
async function limited<T>(f: () => Promise<T>): Promise<T> {
  if (inFlight >= 6) await new Promise<void>((r) => waiting.push(r));
  inFlight++;
  try {
    return await f();
  } finally {
    inFlight--;
    waiting.shift()?.();
  }
}
export function getVerseWordsCached(osis: string, translation = 'rk2011'): Promise<Verse> {
  const key = `${translation}/${osis}`;
  let p = wordsCache.get(key);
  if (!p) {
    p = limited(() => getVerseWords(osis, translation));
    p.catch(() => wordsCache.delete(key));
    wordsCache.set(key, p);
  }
  return p;
}

export function getVerseContext(
  osis: string,
  scope: 'window' | 'pericope' = 'window',
  translation = 'rk2011'
): Promise<VerseContextResponse> {
  return request<VerseContextResponse>(`/verses/${osis}/context?scope=${scope}&translation=${translation}`);
}

/** Word details. With `osis` (and `pos`, the original token position) the answer also describes the
 *  word at that exact place: its form, grammar, and how each translation renders it there. */
export function getWordDetails(strong: string, osis?: string, pos?: number | null): Promise<WordDetails> {
  const q = osis ? `?osis=${osis}${pos != null ? `&pos=${pos}` : ''}` : '';
  return request<WordDetails>(`/words/${strong.toUpperCase()}${q}`);
}

export function getWordOccurrences(strong: string, fromOsis: string, sort = 'similarity'): Promise<WordOccurrence[]> {
  return request<WordOccurrence[]>(`/words/${strong}/occurrences?from=${fromOsis}&sort=${sort}`);
}

export interface ChapterResponse {
  book: { ord: number; osis: string; name_hu: string; name_en: string; testament: string };
  chapter: number;
  chapters: number;
  translation: string;
  verses: (import('./types').PassageVerse & { title?: string | null })[];
}

export interface BookResponse {
  book: ChapterResponse['book'];
  chapters: number;
  verse_counts: number[];
}

const chapterCache = new Map<string, Promise<ChapterResponse>>();
/** A whole chapter (cached: expanding a result step by step asks for it once). */
export function getChapter(book: string, chapter: number, translation = 'rk2011'): Promise<ChapterResponse> {
  const key = `${translation}/${book}/${chapter}`;
  let p = chapterCache.get(key);
  if (!p) {
    p = request<ChapterResponse>(`/read/${book}/${chapter}?translation=${translation}`);
    p.catch(() => chapterCache.delete(key));
    chapterCache.set(key, p);
  }
  return p;
}

export function getBook(book: string, translation = 'rk2011'): Promise<BookResponse> {
  return request<BookResponse>(`/read/${book}?translation=${translation}`);
}

/** The translations the API serves (the Rust API lists only the launched ones and rejects others). */
export function getTranslations(): Promise<{ id: string; name: string; lang: string }[]> {
  return request(`/translations`);
}

/** Passages the graph links to the given verses (cross-references), without those on screen. */
export function getRelated(osis: string[], exclude: string[], translation = 'rk2011', limit = 5): Promise<{ items: RelatedPassage[]; source: string }> {
  const q = `osis=${osis.join(',')}&exclude=${exclude.join(',')}&translation=${translation}&limit=${limit}`;
  return request(`/related?${q}`);
}

/** A person, place, group or event. `osis` is the verse it was clicked in (listed first). */
export function getEntity(id: string, translation = 'rk2011', osis?: string | null, vfrom = 0, vn = 12): Promise<EntityDetails> {
  const more = vfrom ? `&vfrom=${vfrom}&vn=${vn}` : '';
  return request<EntityDetails>(`/entities/${encodeURIComponent(id)}?translation=${translation}${osis ? `&osis=${osis}` : ''}${more}`);
}

/** The names in a query (people, places ...) and whom each can mean. */
export interface RouteDecision {
  intent: 'topic' | 'name_lookup' | 'relation' | 'pair' | 'events' | 'word_study';
  score: number;
  margin: number;
  scores: Record<string, number>;
}
export function getNames(
  q: string,
  translation = 'rk2011'
): Promise<{ names: NameMatch[]; suggestions?: GraphPerson[]; answer?: GraphAnswer | null; graph_answer?: GraphAnswer | null; route?: RouteDecision | null; answer_held_back?: boolean }> {
  return request(`/names?q=${encodeURIComponent(q)}&translation=${translation}`);
}
