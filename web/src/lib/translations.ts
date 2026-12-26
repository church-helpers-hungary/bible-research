// The translations a reader can pick (gear menu), and verse texts of another translation for the
// parallel line under each verse.
import { getTranslations, getChapter, BOOKS } from './api';

export interface Translation {
  id: string;
  label: string;
  lang: 'hu' | 'en';
  name: string;
}

// reading translations, in menu order (the original-language texts are offered as 'orig' instead)
export const KNOWN: Translation[] = [
  { id: 'rk2011', label: 'RK2011', lang: 'hu', name: 'Revideált Károli (2011)' },
  { id: 'ruf', label: 'RÚF', lang: 'hu', name: 'Revideált Új Fordítás (2014)' },
  { id: 'uf', label: 'ÚF', lang: 'hu', name: 'Újfordítású Biblia (1990)' },
  { id: 'karoli1908', label: 'Károli', lang: 'hu', name: 'Károli Gáspár (1908)' },
  { id: 'knb', label: 'KNB', lang: 'hu', name: 'Káldi-Neovulgata' },
  { id: 'efo', label: 'EFO', lang: 'hu', name: 'Egyszerű fordítás (2012)' },
  { id: 'bsb', label: 'BSB', lang: 'en', name: 'Berean Standard Bible' },
  { id: 'kjv', label: 'KJV', lang: 'en', name: 'King James Version' }
];

let listed: Promise<Translation[]> | null = null;
/** The reading translations the API serves (all known ones if the list cannot be loaded). */
export function readingTranslations(): Promise<Translation[]> {
  listed ??= getTranslations()
    .then((list) => {
      const served = new Set(list.map((t) => t.id));
      return KNOWN.filter((t) => served.has(t.id));
    })
    .catch(() => {
      listed = null;
      return KNOWN;
    });
  return listed;
}

export const labelOf = (id: string) =>
  id === 'orig' ? 'eredeti' : id === 'sblgnt' ? 'SBLGNT' : id === 'wlc' ? 'WLC' : KNOWN.find((t) => t.id === id)?.label ?? id.toUpperCase();

const NT = new Set(BOOKS.filter((b) => b.testament === 'NT').map((b) => b.osis));
/** 'orig' means the Greek NT or the Hebrew OT, by book. */
export const resolveParallel = (par: string, book: string) => (par === 'orig' ? (NT.has(book) ? 'sblgnt' : 'wlc') : par);
export const isRtl = (translation: string) => translation === 'wlc';

/** Verse texts (osis -> text) of `par` for the given verses, one chapter request per chapter (cached). */
export async function parallelTexts(osisList: string[], par: string): Promise<Map<string, string>> {
  const out = new Map<string, string>();
  if (!par || !osisList.length) return out;
  const chapters = [...new Set(osisList.map((o) => o.split('.').slice(0, 2).join('.')))];
  await Promise.all(
    chapters.map(async (bc) => {
      const [b, c] = bc.split('.');
      try {
        const ch = await getChapter(b, Number(c), resolveParallel(par, b));
        for (const v of ch.verses) out.set(v.osis, v.text);
      } catch {
        /* not in that translation (e.g. a deuterocanonical chapter): no parallel line */
      }
    })
  );
  return out;
}
