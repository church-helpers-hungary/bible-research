<script lang="ts">
  // Texts about a person, place, event or word, each under its source and licence. Hungarian sources
  // come first and open by default; the STEPBible descriptions were written by an AI model and the
  // label says so. Wikipedia texts link to the full page (CC BY-SA requires source and licence).
  import type { SourcedDescription } from '$lib/types';
  import { lang } from '$lib/stores';

  export let items: SourcedDescription[] = [];
  export let only: string[] | null = null; // show only these sources
  export let except: string[] | null = null; // leave these sources out
  $: hu = $lang === 'hu';
  $: shown = items
    .filter((d) => (!only || only.includes(d.source)) && !(except && except.includes(d.source)))
    .map((d, i) => ({ d, i }))
    .sort((a, b) => rank(a.d, hu) - rank(b.d, hu) || a.i - b.i)
    .map((x) => x.d);

  // [Hungarian label, English label, licence line]
  const LABEL: Record<string, [string, string, string]> = {
    wikipedia_hu: ['Wikipédia (magyar)', 'Wikipedia (Hungarian)', 'CC BY-SA 4.0'],
    wikipedia_en: ['Wikipédia (angol)', 'Wikipedia (English)', 'CC BY-SA 4.0'],
    passage: ['A bibliai szövegben (RÚF)', 'In the Bible text (Hungarian, RÚF)', 'szakaszcímek · első versek'],
    easton: ['Easton bibliai szótára (1897, angol)', "Easton's Bible Dictionary (1897)", 'közkincs · public domain'],
    smith: ['Smith bibliai szótára (1863, angol)', "Smith's Bible Dictionary (1863)", 'közkincs · public domain'],
    isbe: ['ISBE bibliai enciklopédia (1915, angol)', 'International Standard Bible Encyclopedia (1915)', 'közkincs · public domain'],
    hitchcock: ['A név jelentése (Hitchcock, 1869, angol)', "Meaning of the name (Hitchcock's Bible Names, 1869)", 'közkincs · public domain'],
    bdb: ['Brown–Driver–Briggs héber szótár (1906, angol)', 'Brown-Driver-Briggs Hebrew lexicon (1906)', 'közkincs · Open Scriptures CC BY 4.0'],
    tipnr: ['Leírás (angol, gépi)', 'Description (AI-written)', 'STEPBible · CC BY 4.0']
  };
  const ORDER = ['wikipedia_hu', 'passage', 'hitchcock', 'easton', 'smith', 'isbe', 'bdb', 'wikipedia_en', 'tipnr'];
  const ORDER_EN = ['hitchcock', 'easton', 'smith', 'isbe', 'bdb', 'wikipedia_en', 'tipnr', 'wikipedia_hu', 'passage'];
  function rank(d: SourcedDescription, isHu: boolean) {
    const i = (isHu ? ORDER : ORDER_EN).indexOf(d.source);
    return i < 0 ? 99 : i;
  }
  // Hungarian machine translation is shown when there is one; the original stays one tap away
  let original: Record<number, boolean> = {};
  // which sections the reader opened or closed; without this every redraw (the link above, a
  // language switch) would put a section back to its starting state and collapse it
  let opened: Record<number, boolean> = {};
  let seen = items;
  $: if (items !== seen) {
    seen = items;
    original = {};
    opened = {};
  }
  const label = (d: SourcedDescription, isHu: boolean) => {
    const l = (LABEL[d.source] ?? [d.source, d.source, ''])[isHu ? 0 : 1];
    return isHu && d.text_hu ? l.replace(', angol)', ', gépi fordítás)').replace('(angol, gépi)', '(gépi, fordítva)') : l;
  };
  // One section per source: a person known by two names (Joseph / Joses) gets both articles of a
  // dictionary under one heading, each with its own title. `i` stays the index in `shown`.
  $: groups = shown.reduce((acc: { source: string; items: { d: SourcedDescription; i: number }[] }[], d, i) => {
    const g = acc.find((x) => x.source === d.source);
    if (g) g.items.push({ d, i });
    else acc.push({ source: d.source, items: [{ d, i }] });
    return acc;
  }, []);
  const titleOf = (d: SourcedDescription, isHu: boolean) => (isHu && d.title_hu) || d.title;
  const titled = (s: string) => ['easton', 'smith', 'isbe', 'hitchcock'].includes(s) || s.startsWith('wikipedia');
</script>

{#each groups as g, gi}
  {@const d0 = g.items[0].d}
  <details class="group mt-3 border-t border-slate-100 pt-3 dark:border-slate-800" open={opened[gi] ?? (gi === 0 && (d0.lang === 'hu') === hu)} on:toggle={(e) => { if (opened[gi] !== e.currentTarget.open) opened = { ...opened, [gi]: e.currentTarget.open }; }}>
    <summary class="flex cursor-pointer list-none items-baseline justify-between gap-3 text-[13px] text-slate-600 dark:text-slate-300">
      <span>{label(d0, hu)}{#if titled(g.source)}{@const ts = [...new Set(g.items.map((x) => titleOf(x.d, hu)).filter(Boolean))]}{#if ts.length}<span class="ml-1.5 text-slate-400">· {ts.join(' · ')}</span>{/if}{/if}</span>
      <span class="shrink-0 text-[11px] text-slate-400">{(LABEL[g.source] ?? ['', '', ''])[2]}</span>
    </summary>
    {#each g.items as { d, i }}
      {#if g.items.length > 1 && titled(g.source) && d.title}
        <div class="mt-3 text-[12px] font-medium text-slate-500 dark:text-slate-400">{titleOf(d, hu)}</div>
      {/if}
      <p class="{g.items.length > 1 ? 'mt-1' : 'mt-2'} whitespace-pre-line text-[12px] leading-relaxed text-slate-600 dark:text-slate-400" title={d.note}>{hu && d.text_hu && !original[i] ? d.text_hu : d.text}</p>
      {#if hu && d.text_hu}
        <button type="button" class="mt-1 text-[11px] text-slate-400 underline decoration-slate-300 underline-offset-2" on:click={() => (original = { ...original, [i]: !original[i] })}>{original[i] ? 'magyar fordítás' : 'eredeti angol szöveg'}</button>
      {/if}
      {#if d.url}
        <a class="mt-1 inline-block text-[11px] text-sky-700 underline decoration-sky-300 underline-offset-2 dark:text-sky-400" href={d.url} target="_blank" rel="noopener noreferrer">{hu ? 'Teljes szócikk a Wikipédián' : 'Full article on Wikipedia'} ↗</a>
      {/if}
    {/each}
  </details>
{/each}
