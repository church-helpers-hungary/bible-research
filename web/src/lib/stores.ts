import { writable } from 'svelte/store';
import type { WordDetails, EntityDetails, SearchResponse, UserSearchRecord, EvalJudgment } from './types';

// Browser-safe localStorage helper
function persistentWritable<T>(key: string, initial: T) {
  const isBrowser = typeof window !== 'undefined';
  let startVal = initial;
  if (isBrowser) {
    try {
      const stored = localStorage.getItem(key);
      if (stored !== null) {
        startVal = JSON.parse(stored);
      }
    } catch (e) {
      console.warn(`Failed to parse localStorage key ${key}:`, e);
    }
  }
  const store = writable<T>(startVal);
  if (isBrowser) {
    store.subscribe((val) => {
      try {
        localStorage.setItem(key, JSON.stringify(val));
      } catch (e) {
        console.warn(`Failed to write localStorage key ${key}:`, e);
      }
    });
  }
  return store;
}

export const lang = persistentWritable<'hu' | 'en'>('bible_lang', 'hu');
export const depth = persistentWritable<'minimal' | 'technical'>('bible_depth', 'minimal');
export const verseView = persistentWritable<'accented' | 'plain' | 'words' | 'interlinear' | 'parallel'>(
  'bible_verse_view',
  'accented'
);
export const globalContextScope = persistentWritable<'verse' | 'window' | 'pericope'>(
  'bible_context_scope',
  'verse'
);

export const fusionWeights = persistentWritable<{ verse: number; window: number; pericope: number }>(
  'bible_fusion_weights',
  { verse: 0.5, window: 0.25, pericope: 0.25 }
);

// UI transient state
export const selectedWord = writable<WordDetails | null>(null);
// OSIS id of the verse the selected word was clicked in; occurrences are ranked against it.
export const selectedWordOsis = writable<string | null>(null);
export const isWordPanelOpen = writable<boolean>(false);
// A person/place/event opened from a name in the text; shown in the same panel instead of a word.
export const selectedEntity = writable<EntityDetails | null>(null);
export const selectedEntityOsis = writable<string | null>(null);
export const selectedEntityTranslation = writable<string>('rk2011');
export const wordPanelLoading = writable<boolean>(false);
// The same panel also shows lists that are not a word or a name: the related sermons of the search,
// or the reader's search history. A word or name opened on top of them takes the panel over.
export const panelView = writable<'sermons' | 'history' | 'settings' | null>(null);
export const panelSermons = writable<import('./types').SermonRecommendation[]>([]);
// How many popups deep the reader is (1 = the first one); the popup shows a back button above 1.
export const panelDepth = writable<number>(0);
// The deepest popup of the current chain: after going back, swiping forward is possible up to here.
export const panelMaxDepth = writable<number>(0);

export const searchLoading = writable<boolean>(false);
export const searchResults = writable<SearchResponse | null>(null);
export const searchError = writable<string | null>(null);

// Local User Searches (private, stored strictly in browser)
export const userSearches = persistentWritable<UserSearchRecord[]>('bible_user_searches', []);

// Evaluation judgements made by the user in this browser
export const localJudgments = persistentWritable<Record<string, EvalJudgment>>('bible_eval_judgments', {});

// Word panel size, set by dragging its edge: width (px) on tablets/desktops, height (px) on phones.
export const wordPanelWidth = persistentWritable<number>('bible_word_panel_width', 416);
export const wordPanelHeight = persistentWritable<number>('bible_word_panel_height', 360);
// Show every verse on its own line instead of one flowing paragraph.
export const verseBreaks = persistentWritable<boolean>('bible_verse_breaks', true);

// Reading settings (the gear menu): the translation shown for each interface language, the lines
// under each word (interlinear: English meaning, original word), and a second translation shown
// under each verse ('' = none, 'orig' = Greek for the NT / Hebrew for the OT).
export const translationPref = persistentWritable<{ hu: string; en: string }>('bible_translation', { hu: 'rk2011', en: 'bsb' });
export const interlinearLines = persistentWritable<{ gloss: boolean; orig: boolean }>('bible_interlinear', { gloss: false, orig: false });
export const parallelTranslation = persistentWritable<string>('bible_parallel', '');

// Which search the person wants: 'auto' = the router decides; 'text' = passages only (no graph box,
// no name card); 'graph' = always show what the graph found. Kept for the session, not stored.
export const searchMode = writable<'auto' | 'text' | 'graph'>('auto');
