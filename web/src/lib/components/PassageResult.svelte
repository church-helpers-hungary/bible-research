<script lang="ts">
  // One reading result. Tagged words carry a faint dotted line and open the word panel. Several
  // verses are shown one per line (switchable to a flowing paragraph); the verses the search
  // actually found sit on a light background.
  // "more" widens the passage step by step inside its chapter; then the chapter and the whole
  // book open in the Bible reader.
  import type { Passage, PassageVerse, RelatedPassage } from '$lib/types';
  import { lang, depth, selectedWord, selectedEntity, verseBreaks, translationPref, interlinearLines, parallelTranslation } from '$lib/stores';
  import { getVerseContext, getChapter, getRelated } from '$lib/api';
  import { openToken, tokenClass, copyText } from '$lib/wordActions';
  import { parallelTexts, labelOf, resolveParallel, isRtl } from '$lib/translations';
  import InterlinearVerse from './InterlinearVerse.svelte';

  export let passage: Passage;

  const STEP = 3; // verses added on each side per click on "more"

  let verses: PassageVerse[] = passage.verses;
  let expanded = false; // the whole section was loaded
  let reach = 0; // how many verses each side were added around the passage
  let chapterDone = false;
  let busy = false;
  let error: string | null = null;
  let copied: 'ok' | 'fail' | null = null;

  $: many = verses.length > 1;
  $: [book, chapterNo] = passage.anchor_osis.split('.');
  $: hu = $lang === 'hu';
  $: sameChapter = passage.verses.every((v) => v.osis.split('.')[1] === chapterNo);

  // the translation chosen in the settings (the search itself runs on RK2011 / BSB)
  $: tr = $translationPref[$lang] || passage.translation;

  // a new search result (or another translation) replaces what is shown
  $: passage, tr, reset();
  function reset() {
    verses = passage.verses;
    expanded = false;
    reach = 0;
    chapterDone = false;
    error = null;
    if (tr !== passage.translation) localize(passage.verses);
    loadRelated();
  }

  // the same verses in the chosen translation: one chapter request per chapter (cached)
  let localizing = '';
  async function localize(list: PassageVerse[]) {
    const key = (localizing = passage.anchor_osis + tr);
    const chapters = [...new Set(list.map((v) => v.osis.split('.').slice(0, 2).join('.')))];
    const got = new Map<string, PassageVerse>();
    try {
      for (const bc of chapters) {
        const [b, c] = bc.split('.');
        for (const v of (await getChapter(b, Number(c), tr)).verses) got.set(v.osis, v);
      }
    } catch {
      return; // not available in that translation: keep the search translation
    }
    if (key !== localizing) return;
    verses = list.map((v) => {
      const o = got.get(v.osis);
      return o ? { ...v, ref: o.ref, text: o.text, text_plain: o.text_plain, words: o.words || [] } : v;
    });
  }

  // a second translation (or the original text) under each verse
  let parallel = new Map<string, string>();
  $: par = $parallelTranslation && $parallelTranslation !== tr ? $parallelTranslation : '';
  $: loadParallel(verses, par);
  async function loadParallel(list: PassageVerse[], p: string) {
    const got = p ? await parallelTexts(list.map((v) => v.osis), p) : new Map<string, string>();
    if (p === par) parallel = got;
  }
  $: interlinear = $interlinearLines.gloss || $interlinearLines.orig;

  async function open(w: PassageVerse['words'][number], osis: string) {
    const err = await openToken(w, osis, tr);
    if (err) error = err;
  }

  // related passages: cross-references of the verses the search found (the graph), best first
  let related: RelatedPassage[] = [];
  let relatedError: string | null = null;
  let openRelated: string | null = null;
  let relatedFor = '';
  async function loadRelated() {
    const key = passage.anchor_osis + tr;
    if (key === relatedFor) return;
    relatedFor = key;
    related = [];
    relatedError = null;
    openRelated = null;
    // a looked-up reference: every verse asked for is a source; a search: the verses it found
    const hits = passage.verses.filter((v) => passage.match === 'reference' || v.is_hit).map((v) => v.osis);
    try {
      const res = await getRelated(hits.length ? hits : [passage.anchor_osis], passage.verses.map((v) => v.osis), tr, 5);
      if (key === relatedFor) related = res.items;
    } catch (e: any) {
      if (key === relatedFor) relatedError = e?.message || 'error';
    }
  }
  $: shownRelated = related.find((r) => r.osis === openRelated);

  // a long section is shown around its hit verses; this loads the rest
  async function showAll() {
    busy = true;
    error = null;
    try {
      const res = await getVerseContext(passage.anchor_osis, 'pericope', tr);
      const hits = new Set(passage.verses.filter((v) => v.is_hit).map((v) => v.osis));
      verses = res.verses.map((v) => ({
        osis: v.osis, ref: v.ref, verse_num: v.verse_num, text: v.text, text_plain: v.text_plain,
        is_hit: hits.has(v.osis), gap_before: false, words: v.words || []
      }));
      expanded = true;
    } catch (e: any) {
      error = e?.message || (hu ? 'A szakasz nem tölthető be.' : 'The section could not be loaded.');
    } finally {
      busy = false;
    }
  }

  // more: a few verses before and after, inside the chapter, again and again until the chapter is whole
  async function more() {
    busy = true;
    error = null;
    try {
      const ch = await getChapter(book, Number(chapterNo), tr);
      const hits = new Set(passage.verses.filter((v) => v.is_hit).map((v) => v.osis));
      const nums = verses.map((v) => v.verse_num); // widen what is on screen now
      reach += 1;
      const lo = Math.max(1, Math.min(...nums) - STEP);
      const hi = Math.min(ch.verses.length, Math.max(...nums) + STEP);
      verses = ch.verses
        .filter((v) => v.verse_num >= lo && v.verse_num <= hi)
        .map((v) => ({ ...v, is_hit: hits.has(v.osis), gap_before: false, words: v.words || [] }));
      chapterDone = lo === 1 && hi === ch.verses.length;
    } catch (e: any) {
      error = e?.message || (hu ? 'A fejezet nem tölthető be.' : 'The chapter could not be loaded.');
    } finally {
      busy = false;
    }
  }

  async function copy() {
    const ok = await copyText(
      `${passage.ref} (${labelOf(tr)})\n` +
        verses.map((v) => (many ? `${v.verse_num} ` : '') + v.text).join($verseBreaks ? '\n' : ' ')
    );
    copied = ok ? 'ok' : 'fail';
    setTimeout(() => (copied = null), 2000);
  }

  $: widened = reach > 0 || expanded;
  $: canMore = sameChapter && !chapterDone;
  $: firstNum = passage.verses[0]?.verse_num;
  $: readerHref = `/read/${book}/${chapterNo}?t=${tr}&v=${firstNum}`;
  $: bookHref = `/read/${book}?t=${tr}`;
  const link = 'transition hover:text-slate-800 dark:hover:text-slate-200';
</script>

<article class="py-7">
  <header class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 text-[13px]">
    <div class="flex min-w-0 flex-wrap items-baseline gap-x-2">
      <h3 class="font-semibold text-slate-900 dark:text-slate-100">{passage.ref}</h3>
      {#if passage.title}
        <span class="truncate italic text-slate-400">{passage.title}</span>
      {/if}
    </div>
    <div class="flex items-baseline gap-3 text-[12px] text-slate-300 dark:text-slate-600">
      {#if many}
        <button type="button" on:click={() => ($verseBreaks = !$verseBreaks)} class={link} title={hu ? 'Versenként új sor / folyó szöveg' : 'One verse per line / running text'}>
          {$verseBreaks ? '¶' : '≡'}
        </button>
      {/if}
      <button
        type="button"
        on:click={copy}
        class="{link} {copied === 'ok' ? 'font-semibold text-emerald-600 dark:text-emerald-400' : ''} {copied === 'fail' ? 'font-semibold text-rose-600' : ''}"
        aria-live="polite"
      >
        {copied === 'ok' ? (hu ? '✓ másolva' : '✓ copied') : copied === 'fail' ? (hu ? 'nem sikerült' : 'failed') : hu ? 'másol' : 'copy'}
      </button>
    </div>
  </header>

  <div class="font-reading mt-2 text-[19px] leading-[1.75] text-slate-800 dark:text-slate-200 {$verseBreaks ? '' : 'block'}">
    {#each verses as v (v.osis)}
      {#if v.gap_before}<span class="block select-none text-slate-300 dark:text-slate-600">…</span>{/if}
      <span
        class="box-decoration-clone rounded-[3px] {($verseBreaks && many) || interlinear || par ? 'block' : ''} {interlinear && many ? 'mb-3' : ''} {many && v.is_hit ? 'bg-amber-100/70 dark:bg-amber-400/10' : ''}"
        >{#if many && !interlinear}<sup class="mr-1 select-none font-sans text-[10px] font-medium text-slate-400">{v.verse_num}</sup>{/if}{#if interlinear}<InterlinearVerse osis={v.osis} translation={tr} fallback={v.text} num={many ? v.verse_num : null} />{:else if v.words.length}{#each v.words as w}{#if w.strong}<span
                role="button"
                tabindex="0"
                class={tokenClass(w, $selectedWord, $selectedEntity)}
                on:click={() => open(w, v.osis)}
                on:keydown={(e) => e.key === 'Enter' && open(w, v.osis)}>{w.surface}</span>{:else}{w.surface}{/if}{' '}{/each}{:else}{v.text}{' '}{/if}{#if parallel.get(v.osis)}<span
            class="mb-1 block font-reading text-[15px] leading-relaxed text-slate-500 dark:text-slate-400 {isRtl(resolveParallel(par, book)) ? 'text-right font-greek' : ''}"
            dir={isRtl(resolveParallel(par, book)) ? 'rtl' : 'ltr'}
            ><span class="mr-1 font-sans text-[10px] uppercase tracking-wide text-slate-400">{labelOf(resolveParallel(par, book))}</span>{parallel.get(v.osis)}</span
          >{/if}</span
      >
    {/each}
  </div>

  <!-- related passages (cross-references): one quiet line; a reference opens its text below -->
  {#if related.length}
    <div class="mt-3 text-[12px] leading-relaxed text-slate-400">
      <span>{hu ? 'Kapcsolódó:' : 'Related:'}</span>
      {#each related as r, i}
        <button
          type="button"
          on:click={() => (openRelated = openRelated === r.osis ? null : r.osis)}
          class="whitespace-nowrap transition hover:text-slate-800 dark:hover:text-slate-200 {openRelated === r.osis ? 'font-semibold text-slate-700 dark:text-slate-200' : ''}"
          title={(r.section || '') + (hu ? ` · ${r.votes} szavazat (OpenBible)` : ` · ${r.votes} votes (OpenBible)`)}
          >{r.ref}{#if $depth === 'technical'}<span class="ml-0.5 tabular-nums text-[10px]">{r.votes}</span>{/if}</button
        >{i < related.length - 1 ? ' · ' : ''}
      {/each}
    </div>
    {#if shownRelated}
      <div class="mt-2 border-l-2 border-slate-200 pl-3 dark:border-slate-700">
        <div class="flex flex-wrap items-baseline gap-x-2 text-[12px]">
          <span class="font-semibold text-slate-700 dark:text-slate-300">{shownRelated.ref}</span>
          {#if shownRelated.section}<span class="italic text-slate-400">{shownRelated.section}</span>{/if}
          <a href={`/read/${shownRelated.osis.split('.')[0]}/${shownRelated.osis.split('.')[1]}?t=${tr}&v=${shownRelated.osis.split('.')[2]}`} class="text-slate-400 hover:text-slate-800 dark:hover:text-slate-200">{hu ? 'a fejezet →' : 'chapter →'}</a>
        </div>
        <p class="font-reading mt-1 text-[16px] leading-[1.7] text-slate-700 dark:text-slate-300">
          {#each shownRelated.verses as v}{#if shownRelated.verses.length > 1}<sup class="mr-1 select-none font-sans text-[10px] text-slate-400">{v.verse_num}</sup>{/if}{#if v.words.length}{#each v.words as w}{#if w.strong}<span
                  role="button"
                  tabindex="0"
                  class={tokenClass(w, $selectedWord, $selectedEntity)}
                  on:click={() => open(w, v.osis)}
                  on:keydown={(e) => e.key === 'Enter' && open(w, v.osis)}>{w.surface}</span>{:else}{w.surface}{/if}{' '}{/each}{:else}{v.text}{' '}{/if}{/each}
        </p>
      </div>
    {/if}
  {:else if relatedError && $depth === 'technical'}
    <p class="mt-2 font-mono text-[11px] text-slate-400">{hu ? 'kapcsolódó igék: ' : 'related: '}{relatedError}</p>
  {/if}

  <!-- never more than two buttons: first one step, then that step plus the next -->
  <div class="mt-2 flex flex-wrap items-baseline gap-x-5 gap-y-1 text-[12px] text-slate-400">
    {#if !widened}
      {#if passage.truncated}
        <button type="button" on:click={showAll} disabled={busy} class={link}>
          {busy ? '…' : hu ? `az egész szakasz (${passage.total_verses} vers)` : `whole section (${passage.total_verses} verses)`}
        </button>
      {:else if canMore}
        <button type="button" on:click={more} disabled={busy} class={link}>{busy ? '…' : hu ? '+ több vers' : '+ more verses'}</button>
      {:else}
        <a href={readerHref} class={link}>{hu ? `a fejezet olvasása (${chapterNo}.)` : `read chapter ${chapterNo}`}</a>
      {/if}
    {:else}
      {#if canMore}
        <button type="button" on:click={more} disabled={busy} class={link}>{busy ? '…' : hu ? '+ több vers' : '+ more verses'}</button>
        <a href={readerHref} class={link}>{hu ? `a fejezet olvasása (${chapterNo}.)` : `read chapter ${chapterNo}`}</a>
      {:else}
        <a href={readerHref} class={link}>{hu ? `a fejezet olvasása (${chapterNo}.)` : `read chapter ${chapterNo}`}</a>
        <a href={bookHref} class={link}>{hu ? 'a teljes könyv' : 'whole book'}</a>
      {/if}
    {/if}
  </div>

  {#if error}
    <p class="mt-1 text-[12px] text-rose-600 dark:text-rose-400">{error}</p>
  {/if}

  {#if $depth === 'technical'}
    <p class="mt-2 font-mono text-[11px] text-slate-400">
      #{passage.rank} · {passage.view}{passage.match ? ` · ${passage.match}` : ''}
      {#if passage.ranks}
        · RRF {passage.score} · cos {passage.vector_cosine}
        {#each Object.entries(passage.ranks) as [level, r]} · {level} #{r}{/each}
      {:else}
        · TF-IDF {passage.score}
      {/if}
    </p>
  {/if}
</article>
