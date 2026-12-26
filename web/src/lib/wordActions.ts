import { get } from 'svelte/store';
import {
  selectedWord,
  selectedWordOsis,
  isWordPanelOpen,
  wordPanelLoading,
  selectedEntity,
  selectedEntityOsis,
  selectedEntityTranslation,
  panelDepth,
  panelMaxDepth,
  panelView,
  lang
} from './stores';
import { goto } from '$app/navigation';
import { getWordDetails, getEntity } from './api';

// The open popup lives in the URL (?w=G26&at=John.3.16&pos=4 or ?e=<id>&at=<osis>), so every word
// and name is a link: it can be shared, reloaded, and the browser's Back returns to the previous one.
// `shown` is the key of what the panel holds (or is loading); syncPanelFromUrl() loads what the URL
// says after Back / Forward / a pasted link.
let shown = '';
const keyOf = (q: URLSearchParams) =>
  q.get('e') ? `e|${q.get('e')}|${q.get('at') ?? ''}` : q.get('w') ? `w|${q.get('w')}|${q.get('at') ?? ''}|${q.get('pos') ?? ''}` : '';
const PANEL_KEYS = ['e', 'w', 'at', 'pos'];

function pushPanel(params: Record<string, string | null | undefined>) {
  const url = new URL(window.location.href);
  const wasOpen = !!keyOf(url.searchParams);
  PANEL_KEYS.forEach((k) => url.searchParams.delete(k));
  for (const [k, v] of Object.entries(params)) if (v != null && v !== '') url.searchParams.set(k, String(v));
  shown = keyOf(url.searchParams);
  const depth = shown ? (wasOpen ? get(panelDepth) : 0) + 1 : 0;
  panelDepth.set(depth);
  panelMaxDepth.set(depth); // a new item drops whatever was ahead in the history
  if (url.href !== window.location.href) goto(url, { reset: false, state: { panel: depth } }); // reset: false keeps the scroll and focus
}

async function loadWord(strong: string, osis: string, pos?: number | null): Promise<string | null> {
  const key = shown;
  wordPanelLoading.set(true);
  isWordPanelOpen.set(true);
  try {
    const details = await getWordDetails(strong, osis, pos);
    if (shown !== key) return null; // something else was opened meanwhile
    selectedEntity.set(null);
    selectedWordOsis.set(osis);
    selectedWord.set(details);
    return null;
  } catch (e: any) {
    if (!get(selectedWord) && !get(selectedEntity)) closePanel();
    return e?.message || 'A szó adatai nem tölthetők be. / The word could not be loaded.';
  } finally {
    wordPanelLoading.set(false);
  }
}

async function loadEntity(id: string, osis: string | null, translation: string): Promise<string | null> {
  const key = shown;
  wordPanelLoading.set(true);
  isWordPanelOpen.set(true);
  try {
    const details = await getEntity(id, translation, osis);
    if (shown !== key) return null;
    selectedWord.set(null);
    selectedEntityOsis.set(osis);
    selectedEntityTranslation.set(translation);
    selectedEntity.set(details);
    return null;
  } catch (e: any) {
    if (!get(selectedWord) && !get(selectedEntity)) closePanel();
    return e?.message || 'A név adatai nem tölthetők be. / The name could not be loaded.';
  } finally {
    wordPanelLoading.set(false);
  }
}

/** Click on a tagged word: open its panel; click on the word that is already open: close it. */
export async function openWord(strong: string | null | undefined, osis: string, pos?: number | null): Promise<string | null> {
  if (!strong) return null;
  if (get(isWordPanelOpen) && get(selectedWord)?.strong === strong && get(selectedWordOsis) === osis) {
    closePanel();
    return null;
  }
  pushPanel({ w: strong, at: osis, pos: pos == null ? null : String(pos) });
  return loadWord(strong, osis, pos);
}

/** Click on a name: open the person/place in the same panel; the same name again closes it. */
export async function openEntity(id: string, osis: string | null, translation = 'rk2011'): Promise<string | null> {
  if (get(isWordPanelOpen) && get(selectedEntity)?.id === id && get(selectedEntityOsis) === osis) {
    closePanel();
    return null;
  }
  pushPanel({ e: id, at: osis });
  return loadEntity(id, osis, translation);
}

/** After any navigation (Back, Forward, a pasted link): make the panel show what the URL says. */
export function syncPanelFromUrl(url: URL, depth: number | undefined) {
  const q = url.searchParams;
  const key = keyOf(q);
  const d = key ? depth ?? 1 : 0;
  panelDepth.set(d);
  panelMaxDepth.update((m) => (d === 0 ? 0 : Math.max(m, d)));
  if (key === shown) return;
  shown = key;
  if (!key) {
    isWordPanelOpen.set(false);
    selectedWord.set(null);
    selectedEntity.set(null);
    panelView.set(null);
  } else if (q.get('e')) {
    loadEntity(q.get('e')!, q.get('at') || null, get(lang) === 'hu' ? 'rk2011' : 'bsb');
  } else {
    const pos = q.get('pos');
    loadWord(q.get('w')!, q.get('at') ?? '', pos == null ? null : Number(pos));
  }
}

/** The popup's back button: the previous word or name. */
export function panelBack() {
  window.history.back();
}

/** A word in the text: a name opens its person/place, any other tagged word its word study. */
export function openToken(
  w: { strong?: string | null; pos?: number | null; entity?: string | null },
  osis: string,
  translation = 'rk2011'
): Promise<string | null> {
  return w.entity ? openEntity(w.entity, osis, translation) : openWord(w.strong, osis, w.pos);
}

/** Class of a clickable word: names get their own faint underline; the open word/name is marked. */
export function tokenClass(
  w: { strong?: string | null; entity?: string | null },
  word: { strong: string } | null,
  entity: { id: string } | null
): string {
  const on = w.entity ? entity?.id === w.entity : !!w.strong && word?.strong === w.strong;
  return 'word' + (w.entity ? ' word-name' : '') + (on ? ' word-on' : '');
}

export function closePanel() {
  isWordPanelOpen.set(false);
  selectedWord.set(null);
  selectedEntity.set(null);
  panelView.set(null);
  if (shown) pushPanel({}); // the URL without the popup; Back opens it again
}

/** Show a list (sermons, history) in the word panel; the same list again closes it. */
export function openPanelView(view: 'sermons' | 'history' | 'settings') {
  if (get(isWordPanelOpen) && get(panelView) === view && !get(selectedWord) && !get(selectedEntity)) {
    closePanel();
    return;
  }
  if (shown) pushPanel({}); // a word or name was open: leave it in the history, show the list
  selectedWord.set(null);
  selectedEntity.set(null);
  panelDepth.set(0);
  panelView.set(view);
  isWordPanelOpen.set(true);
}

/** Copy text; falls back to a hidden textarea where the clipboard API is blocked. Returns success. */
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    try {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand('copy');
      ta.remove();
      return ok;
    } catch {
      return false;
    }
  }
}
