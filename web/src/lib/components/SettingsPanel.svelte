<script lang="ts">
  // Reading settings, shown in the word panel (gear button, top right): which translation to read,
  // what to show under each word (interlinear), a second translation under each verse, and the
  // detailed (technical) view. Applies to the search results and the reader; kept in this browser.
  import { onMount } from 'svelte';
  import { page } from '$app/state';
  import { goto } from '$app/navigation';
  import { lang, depth, verseBreaks, translationPref, interlinearLines, parallelTranslation } from '$lib/stores';
  import { readingTranslations, type Translation } from '$lib/translations';

  let all: Translation[] = [];
  onMount(async () => (all = await readingTranslations()));

  $: hu = $lang === 'hu';
  $: mine = all.filter((t) => t.lang === $lang);
  $: current = $translationPref[$lang];

  function pick(id: string) {
    $translationPref = { ...$translationPref, [$lang]: id };
    if ($parallelTranslation === id) $parallelTranslation = '';
    // the reader keeps its translation in the URL (?t=): follow the new choice there too
    if (page.url.pathname.startsWith('/read') && page.url.searchParams.has('t')) {
      const url = new URL(page.url);
      url.searchParams.set('t', id);
      goto(url, { reset: false });
    }
  }

  const row = 'flex w-full items-center justify-between gap-3 py-1.5 text-left';
  const chip = (on: boolean) =>
    'rounded-full border px-2.5 py-1 text-[12px] transition ' +
    (on
      ? 'border-slate-900 bg-slate-900 text-white dark:border-slate-100 dark:bg-slate-100 dark:text-slate-900'
      : 'border-slate-200 text-slate-600 hover:border-slate-400 dark:border-slate-700 dark:text-slate-300');
</script>

<h2 class="font-reading text-[22px] font-semibold leading-tight text-slate-900 dark:text-slate-50">{hu ? 'Beállítások' : 'Settings'}</h2>
<p class="mt-1 text-[12px] text-slate-400">{hu ? 'A keresésre és az olvasóra is érvényes, ebben a böngészőben tárolva.' : 'For search and the reader; kept in this browser.'}</p>
<div class="mt-4 text-[13px] text-slate-700 dark:text-slate-300">
<h3 class="text-[11px] uppercase tracking-wide text-slate-400">{hu ? 'Fordítás' : 'Translation'}</h3>
<div class="mt-2 flex flex-wrap gap-1.5">
  {#each mine as t}
    <button type="button" class={chip(current === t.id)} title={t.name} on:click={() => pick(t.id)}>{t.label}</button>
  {/each}
</div>

<h3 class="mt-4 border-t border-slate-100 pt-3 text-[11px] uppercase tracking-wide text-slate-400 dark:border-slate-800">{hu ? 'A szavak alatt' : 'Under each word'}</h3>
<label class={row}>
  <span>{hu ? 'angol jelentés' : 'English meaning'}</span>
  <input type="checkbox" class="size-4 accent-amber-600" checked={$interlinearLines.gloss} on:change={(e) => ($interlinearLines = { ...$interlinearLines, gloss: e.currentTarget.checked })} />
</label>
<label class={row}>
  <span>{hu ? 'eredeti szó (görög / héber)' : 'original word (Greek / Hebrew)'}</span>
  <input type="checkbox" class="size-4 accent-amber-600" checked={$interlinearLines.orig} on:change={(e) => ($interlinearLines = { ...$interlinearLines, orig: e.currentTarget.checked })} />
</label>

<h3 class="mt-4 border-t border-slate-100 pt-3 text-[11px] uppercase tracking-wide text-slate-400 dark:border-slate-800">{hu ? 'Párhuzamos szöveg a vers alatt' : 'Parallel text under each verse'}</h3>
<div class="mt-2 flex flex-wrap gap-1.5">
  <button type="button" class={chip(!$parallelTranslation)} on:click={() => ($parallelTranslation = '')}>{hu ? 'nincs' : 'none'}</button>
  <button type="button" class={chip($parallelTranslation === 'orig')} title={hu ? 'görög (ÚSZ) / héber (ÓSZ)' : 'Greek (NT) / Hebrew (OT)'} on:click={() => ($parallelTranslation = 'orig')}>{hu ? 'eredeti' : 'original'}</button>
  {#each all.filter((t) => t.id !== current) as t}
    <button type="button" class={chip($parallelTranslation === t.id)} title={t.name} on:click={() => ($parallelTranslation = t.id)}>{t.label}</button>
  {/each}
</div>

<h3 class="mt-4 border-t border-slate-100 pt-3 text-[11px] uppercase tracking-wide text-slate-400 dark:border-slate-800">{hu ? 'Megjelenés' : 'Display'}</h3>
<label class={row}>
  <span>{hu ? 'versenként új sor' : 'one verse per line'}</span>
  <input type="checkbox" class="size-4 accent-amber-600" bind:checked={$verseBreaks} />
</label>
<label class={row}>
  <span>{hu ? 'részletek (mért adatok, súlyok)' : 'details (measured numbers, weights)'}</span>
  <input type="checkbox" class="size-4 accent-amber-600" checked={$depth === 'technical'} on:change={(e) => ($depth = e.currentTarget.checked ? 'technical' : 'minimal')} />
</label>
</div>
