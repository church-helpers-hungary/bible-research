<script lang="ts">
  // One chapter, for reading. Tagged words open the word panel; ?v=16 or ?v=16-18 marks verses.
  import { page } from '$app/state';
  import { afterNavigate } from '$app/navigation';
  import { tick } from 'svelte';
  import { getChapter, getTranslations, type ChapterResponse } from '$lib/api';
  import { onMount } from 'svelte';
  import { lang, selectedWord, selectedEntity, verseBreaks, translationPref, interlinearLines, parallelTranslation } from '$lib/stores';
  import { KNOWN, parallelTexts, labelOf, resolveParallel, isRtl } from '$lib/translations';
  import InterlinearVerse from '$lib/components/InterlinearVerse.svelte';
  import { openToken, tokenClass } from '$lib/wordActions';

  let data: ChapterResponse | null = null;
  let error: string | null = null;
  // `page` is read after each navigation: the same component stays mounted when only the chapter or
  // ?t= changes, so reading it inside `$:` would never update.
  let book = '';
  let chapter = 0;
  let tParam: string | null = null;
  let vParam: string | null = null;
  function sync() {
    book = page.params.book ?? '';
    chapter = Number(page.params.chapter);
    tParam = page.url.searchParams.get('t');
    vParam = page.url.searchParams.get('v');
    // a translation picked here becomes the reading choice everywhere (search results too)
    const k = KNOWN.find((x) => x.id === tParam);
    if (k && $translationPref[k.lang] !== k.id) $translationPref = { ...$translationPref, [k.lang]: k.id };
  }
  sync();
  afterNavigate(sync);
  $: t = tParam || $translationPref[$lang] || ($lang === 'hu' ? 'rk2011' : 'bsb');
  $: hu = $lang === 'hu';
  $: marked = parseMarks(vParam);
  $: if (book) load(book, chapter, t);

  const allTranslations = [
    ['rk2011', 'RK2011'],
    ['ruf', 'RUF'],
    ['uf', 'UF'],
    ['efo', 'EFO'],
    ['karoli1908', 'Károli'],
    ['knb', 'KNB'],
    ['bsb', 'BSB'],
    ['kjv', 'KJV']
  ];
  // only the ones the API actually serves (the Rust API answers 400 for the others)
  let available: Set<string> | null = null;
  onMount(async () => {
    try {
      available = new Set((await getTranslations()).map((t) => t.id));
    } catch {
      available = null;
    }
  });
  $: translations = available ? allTranslations.filter(([id]) => available!.has(id)) : allTranslations;

  function parseMarks(v: string | null): Set<number> {
    const out = new Set<number>();
    for (const part of (v || '').split(',')) {
      const [a, b] = part.split('-').map(Number);
      if (a) for (let n = a; n <= (b || a); n++) out.add(n);
    }
    return out;
  }

  async function load(b: string, c: number, tr: string) {
    error = null;
    try {
      data = await getChapter(b, c, tr);
      await tick();
      const first = [...marked][0];
      if (first) document.getElementById(`v${first}`)?.scrollIntoView({ block: 'center' });
      else window.scrollTo({ top: 0 });
    } catch (e: any) {
      data = null;
      error = e?.message;
    }
  }

  let wordError: string | null = null;
  async function word(w: { strong?: string | null; pos?: number | null; entity?: string | null }, osis: string) {
    wordError = await openToken(w, osis, t);
  }
  $: name = data ? (hu ? data.book.name_hu : data.book.name_en) : '';

  $: interlinear = $interlinearLines.gloss || $interlinearLines.orig;
  // a second translation (or the original text) under each verse
  $: par = $parallelTranslation && $parallelTranslation !== t ? $parallelTranslation : '';
  $: parId = par ? resolveParallel(par, book) : '';
  let parallel = new Map<string, string>();
  $: loadParallel(data, par);
  async function loadParallel(d: ChapterResponse | null, p: string) {
    const got = d && p ? await parallelTexts(d.verses.map((v) => v.osis), p) : new Map<string, string>();
    if (p === par) parallel = got;
  }
</script>

<div class="mx-auto w-full max-w-2xl px-5 pt-4 sm:px-8">
  <div class="flex flex-wrap items-baseline justify-between gap-2 text-[12px] text-slate-400">
    <a href="/read/{book}?t={t}" class="hover:text-slate-900 dark:hover:text-slate-100">← {name || book} · {hu ? 'a teljes könyv' : 'whole book'}</a>
    <span class="flex gap-3">
      {#each translations as [id, label]}
        <a href="/read/{book}/{chapter}?t={id}{vParam ? `&v=${vParam}` : ''}" class="hover:text-slate-900 dark:hover:text-slate-100 {t === id ? 'font-semibold text-slate-900 dark:text-slate-100' : ''}">{label}</a>
      {/each}
      <button type="button" on:click={() => ($verseBreaks = !$verseBreaks)} class="hover:text-slate-900 dark:hover:text-slate-100" title={hu ? 'Versenként új sor / folyó szöveg' : 'One verse per line / running text'}>{$verseBreaks ? '¶' : '≡'}</button>
    </span>
  </div>

  {#if error}
    <p class="mt-6 text-[14px] text-rose-600">{error}</p>
  {:else if data}
    <h1 class="font-reading mt-3 text-[26px] font-semibold text-slate-900 dark:text-slate-100">{name} {data.chapter}</h1>
    <div class="font-reading mt-4 text-[19px] leading-[1.75] text-slate-800 dark:text-slate-200">
      {#each data.verses as v, i (v.osis)}
        {#if v.title && (i === 0 || data.verses[i - 1].title !== v.title)}
          <h2 class="font-sans mt-5 block text-[13px] font-semibold italic text-slate-500">{v.title}</h2>
        {/if}
        <span id="v{v.verse_num}" class="box-decoration-clone rounded-[3px] {$verseBreaks || interlinear || par ? 'block' : ''} {interlinear ? 'mb-3' : ''} {marked.has(v.verse_num) ? 'bg-amber-100/70 dark:bg-amber-400/10' : ''}"
          >{#if interlinear}<InterlinearVerse osis={v.osis} translation={t} fallback={v.text} num={v.verse_num} />{:else}<sup class="mr-1 select-none font-sans text-[10px] font-medium text-slate-400">{v.verse_num}</sup>{/if}{#if interlinear}{:else if v.words?.length}{#each v.words as w}{#if w.strong}<span
                  role="button"
                  tabindex="0"
                  class={tokenClass(w, $selectedWord, $selectedEntity)}
                  on:click={() => word(w, v.osis)}
                  on:keydown={(e) => e.key === 'Enter' && word(w, v.osis)}>{w.surface}</span>{:else}{w.surface}{/if}{' '}{/each}{:else}{v.text}{' '}{/if}{#if parallel.get(v.osis)}<span
              class="mb-1 block text-[15px] leading-relaxed text-slate-500 dark:text-slate-400 {isRtl(parId) ? 'text-right font-greek' : ''}"
              dir={isRtl(parId) ? 'rtl' : 'ltr'}
              ><span class="mr-1 font-sans text-[10px] uppercase tracking-wide text-slate-400">{labelOf(parId)}</span>{parallel.get(v.osis)}</span
            >{/if}</span
        >
      {/each}
    </div>
    {#if wordError}<p class="mt-2 text-[12px] text-rose-600">{wordError}</p>{/if}

    <nav class="mt-8 flex justify-between pb-4 text-[14px] text-slate-500">
      {#if chapter > 1}<a href="/read/{book}/{chapter - 1}?t={t}" class="hover:text-slate-900 dark:hover:text-slate-100">← {chapter - 1}.</a>{:else}<span></span>{/if}
      {#if chapter < data.chapters}<a href="/read/{book}/{chapter + 1}?t={t}" class="hover:text-slate-900 dark:hover:text-slate-100">{chapter + 1}. →</a>{/if}
    </nav>
  {:else}
    <p class="mt-6 text-slate-300">…</p>
  {/if}
</div>
