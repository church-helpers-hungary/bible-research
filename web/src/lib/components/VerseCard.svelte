<script lang="ts">
  // One search result, built for reading: reference line, then the text. Every tagged word is
  // clickable and opens the word panel. Context (±1 verse, whole section) and the interlinear view
  // are quiet text switches, not buttons.
  import type { SearchHit, WordToken, EvalJudgment, ContextVerse } from '$lib/types';
  import {
    lang,
    depth,
    verseView,
    selectedWord,
    selectedWordOsis,
    isWordPanelOpen,
    wordPanelLoading,
    globalContextScope,
    fusionWeights
  } from '$lib/stores';
  import { getWordDetails, getVerseWords, getVerseContext } from '$lib/api';
  import { createEventDispatcher, onMount } from 'svelte';

  export let hit: SearchHit;
  export let isEvalMode = false;
  export let expectedStatus: 'primary' | 'related' | 'unexpected' | null = null;
  export let userRating: 'primary' | 'related' | 'not_relevant' | null = null;
  export let primaryVerses: string[] = [];
  export let relatedVerses: string[] = [];
  export let allJudgments: Record<string, EvalJudgment> = {};
  export let activeQuestionId: string | number | null = null;

  type Rating = 'primary' | 'related' | 'not_relevant';
  const dispatch = createEventDispatcher();

  let copied = false;
  let wordsData: WordToken[] | null = null;
  let loadedFor = '';
  let wordsError: string | null = null;

  let cardScope: 'verse' | 'window' | 'pericope' = 'verse';
  let userOverrodeScope = false;
  let contextVerses: ContextVerse[] = [];
  let loadingContext = false;
  let contextError: string | null = null;
  let contextTitle = '';
  let judgeOsis: string | null = null; // eval mode: verse whose rating row is open

  $: verse = hit.verse;
  $: isEnglishVerse = verse.translation === 'bsb' || verse.translation === 'kjv';
  $: interlinear = $verseView === 'interlinear';

  $: if ($globalContextScope && !userOverrodeScope) cardScope = $globalContextScope;
  $: if (cardScope !== 'verse') loadContext(cardScope);

  // words of the hit verse: needed for clickable text and for the interlinear view
  $: if (verse.osis + verse.translation !== loadedFor) loadWords();
  onMount(loadWords);

  async function loadWords() {
    loadedFor = verse.osis + verse.translation;
    wordsError = null;
    try {
      wordsData = (await getVerseWords(verse.osis, verse.translation)).words || [];
    } catch (e: any) {
      wordsData = null;
      wordsError = e?.message || 'A szavak nem tölthetők be.';
    }
  }

  async function loadContext(scope: 'window' | 'pericope') {
    loadingContext = true;
    contextError = null;
    try {
      const res = await getVerseContext(verse.osis, scope, verse.translation);
      contextVerses = res.verses || [];
      contextTitle = res.title || '';
    } catch (e: any) {
      contextVerses = [];
      contextError = e?.message || 'A környező versek nem tölthetők be.';
    } finally {
      loadingContext = false;
    }
  }

  async function openWord(strong: string | null | undefined, osis: string, pos?: number | null) {
    if (!strong) return;
    $wordPanelLoading = true;
    $isWordPanelOpen = true;
    try {
      const details = await getWordDetails(strong, osis, pos);
      $selectedWordOsis = osis;
      $selectedWord = details;
    } catch (e: any) {
      $isWordPanelOpen = false;
      wordsError = e?.message || 'A szó adatai nem tölthetők be.';
    } finally {
      $wordPanelLoading = false;
    }
  }

  function setScope(s: 'verse' | 'window' | 'pericope') {
    userOverrodeScope = true;
    cardScope = s;
  }

  function handleCopy() {
    const text =
      cardScope !== 'verse' && contextVerses.length > 0
        ? contextVerses.map((v) => `${v.ref}: ${v.text}`).join('\n')
        : `${verse.ref} (${verse.translation.toUpperCase()}): ${verse.text}`;
    navigator.clipboard.writeText(text);
    copied = true;
    setTimeout(() => (copied = false), 1500);
  }

  const judge = (osis: string, rating: Rating) => dispatch('judge', { osis, rating });
  const ratingOf = (osis: string, isTarget: boolean): Rating | null => {
    const key = activeQuestionId ? `${activeQuestionId}_${osis}` : '';
    return key && allJudgments[key] ? (allJudgments[key].rating as Rating) : isTarget ? userRating : null;
  };
  const expectedOf = (osis: string) =>
    !isEvalMode ? null : primaryVerses.includes(osis) ? 'primary' : relatedVerses.includes(osis) ? 'related' : null;

  // expected verses that sit in the shown passage but are not the hit itself
  $: nearbyExpected =
    isEvalMode && cardScope !== 'verse' ? contextVerses.filter((cv) => !cv.is_target && expectedOf(cv.osis)) : [];

  const wordClass = (strong: string | null | undefined, selected: string | undefined) =>
    'word ' + (strong && strong === selected ? 'word-on' : '');

  const scopes: { id: 'verse' | 'window' | 'pericope'; hu: string; en: string }[] = [
    { id: 'verse', hu: 'vers', en: 'verse' },
    { id: 'window', hu: '±1', en: '±1' },
    { id: 'pericope', hu: 'szakasz', en: 'section' }
  ];
</script>

<article class="py-6">
  <!-- reference line -->
  <header class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 text-[13px]">
    <div class="flex min-w-0 flex-wrap items-baseline gap-x-2">
      <span class="tabular-nums text-slate-300 dark:text-slate-600">{hit.rank}</span>
      <h3 class="font-semibold text-slate-900 dark:text-slate-100">{verse.ref}</h3>
      <span class="text-[11px] uppercase tracking-wide text-slate-400">{verse.translation}</span>
      {#if contextTitle || hit.pericope_title}
        <span class="truncate italic text-slate-400">{contextTitle || hit.pericope_title}</span>
      {/if}
      {#if isEvalMode && expectedStatus === 'primary'}
        <span class="font-medium text-emerald-600 dark:text-emerald-400">★ elvárt elsődleges</span>
      {:else if isEvalMode && expectedStatus === 'related'}
        <span class="font-medium text-blue-600 dark:text-blue-400">● elvárt kapcsolódó</span>
      {/if}
    </div>

    <div class="flex items-baseline gap-3 text-[12px] text-slate-400">
      {#each scopes as sc}
        <button
          type="button"
          on:click={() => setScope(sc.id)}
          class="transition hover:text-slate-900 dark:hover:text-slate-100 {cardScope === sc.id ? 'font-semibold text-slate-900 dark:text-slate-100' : ''}"
        >
          {$lang === 'hu' ? sc.hu : sc.en}
        </button>
      {/each}
      <button
        type="button"
        on:click={() => ($verseView = interlinear ? 'accented' : 'interlinear')}
        class="transition hover:text-slate-900 dark:hover:text-slate-100 {interlinear ? 'font-semibold text-slate-900 dark:text-slate-100' : ''}"
        title={$lang === 'hu' ? 'Sorközi: szó / angol / eredeti' : 'Interlinear: word / original'}
      >
        {$lang === 'hu' ? 'sorközi' : 'interlinear'}
      </button>
      <button type="button" on:click={handleCopy} class="transition hover:text-slate-900 dark:hover:text-slate-100" title="Másolás">
        {copied ? '✓' : $lang === 'hu' ? 'másol' : 'copy'}
      </button>
    </div>
  </header>

  {#if nearbyExpected.length}
    <p class="mt-1 text-[12px] text-slate-500">
      {$lang === 'hu' ? 'A szakaszban elvárt:' : 'Expected in this passage:'}
      {#each nearbyExpected as cv, i}
        <span class={expectedOf(cv.osis) === 'primary' ? 'text-emerald-600' : 'text-blue-600'}>{cv.ref}</span>{i < nearbyExpected.length - 1 ? ', ' : ''}
      {/each}
    </p>
  {/if}

  <!-- the text -->
  <div class="font-reading mt-2 text-[19px] leading-[1.75] text-slate-800 dark:text-slate-200">
    {#if cardScope !== 'verse'}
      {#if loadingContext}
        <p class="text-slate-400">…</p>
      {:else if contextError}
        <p class="font-sans text-sm text-rose-600 dark:text-rose-400">{contextError}</p>
      {:else}
        <p>
          {#each contextVerses as cv}
            {@const exp = expectedOf(cv.osis)}
            {@const rating = ratingOf(cv.osis, cv.is_target)}
            <span
              class="box-decoration-clone rounded-[3px] {cv.is_target ? 'bg-amber-100/80 dark:bg-amber-500/15' : ''} {exp === 'primary' ? 'underline decoration-emerald-500 decoration-2 underline-offset-[6px]' : exp === 'related' ? 'underline decoration-blue-500 decoration-2 underline-offset-[6px]' : ''}"
            >{#if isEvalMode}<button
                  type="button"
                  on:click={() => (judgeOsis = judgeOsis === cv.osis ? null : cv.osis)}
                  class="mr-1 align-super font-sans text-[10px] font-semibold leading-none {rating === 'primary' ? 'text-emerald-600' : rating === 'related' ? 'text-blue-600' : rating === 'not_relevant' ? 'text-rose-500' : 'text-slate-400'}"
                  title="Értékelés ({cv.ref})">{cv.verse_num}</button>{:else}<sup class="mr-1 select-none font-sans text-[10px] font-medium text-slate-400">{cv.verse_num}</sup>{/if}{#if cv.words?.length}{#each cv.words as w}{#if w.strong}<span
                      role="button"
                      tabindex="0"
                      class={wordClass(w.strong, $selectedWord?.strong)}
                      on:click={() => openWord(w.strong, cv.osis, w.pos)}
                      on:keydown={(e) => e.key === 'Enter' && openWord(w.strong, cv.osis, w.pos)}>{w.surface}</span>{:else}{w.surface}{/if}{' '}{/each}{:else}{cv.text}{' '}{/if}</span>
          {/each}
        </p>

        {#if isEvalMode && judgeOsis}
          {@const jv = contextVerses.find((c) => c.osis === judgeOsis)}
          {#if jv}
            {@const jr = ratingOf(jv.osis, jv.is_target)}
            <div class="mt-2 flex flex-wrap items-center gap-3 font-sans text-[12px] text-slate-500">
              <span class="font-semibold text-slate-700 dark:text-slate-300">{jv.ref}</span>
              <button type="button" on:click={() => judge(jv.osis, 'primary')} class={jr === 'primary' ? 'font-semibold text-emerald-600' : 'hover:text-emerald-600'}>elsődleges</button>
              <button type="button" on:click={() => judge(jv.osis, 'related')} class={jr === 'related' ? 'font-semibold text-blue-600' : 'hover:text-blue-600'}>kapcsolódó</button>
              <button type="button" on:click={() => judge(jv.osis, 'not_relevant')} class={jr === 'not_relevant' ? 'font-semibold text-rose-600' : 'hover:text-rose-600'}>nem releváns</button>
            </div>
          {/if}
        {/if}
      {/if}
    {:else if interlinear && wordsData}
      <!-- word / English (for a Hungarian text) / original, stacked. Words sharing one original
           word show the lower lines only under the last of them. -->
      <div class="flex flex-wrap items-start gap-x-3 gap-y-3">
        {#each wordsData as w, i}
          {@const sameAsNext = i < wordsData.length - 1 && w.token_pos != null && wordsData[i + 1].token_pos === w.token_pos}
          <svelte:element
            this={w.strong ? 'button' : 'div'}
            type={w.strong ? 'button' : undefined}
            on:click={() => openWord(w.strong, verse.osis, w.token_pos)}
            class="flex flex-col items-start rounded-[3px] text-left {w.strong ? 'cursor-pointer hover:bg-amber-50 dark:hover:bg-amber-500/10' : ''} {w.strong && w.strong === $selectedWord?.strong ? 'word-on' : ''}"
            title={w.orig?.translit || ''}
          >
            <span class="leading-7">{w.surface}</span>
            {#if !isEnglishVerse}
              <span class="min-h-[1rem] font-sans text-[12px] italic leading-4 text-slate-400">{!sameAsNext && w.en ? w.en : ''}</span>
            {/if}
            <span class="font-greek min-h-[1.25rem] text-[15px] leading-5 text-amber-700 dark:text-amber-400" dir={w.strong?.startsWith('H') ? 'rtl' : 'ltr'}>{!sameAsNext && w.orig ? w.orig.surface : ''}</span>
          </svelte:element>
        {/each}
      </div>
    {:else if wordsData && wordsData.length}
      <p>
        {#each wordsData as w}{#if w.strong}<span
              role="button"
              tabindex="0"
              class={wordClass(w.strong, $selectedWord?.strong)}
              on:click={() => openWord(w.strong, verse.osis, w.token_pos)}
              on:keydown={(e) => e.key === 'Enter' && openWord(w.strong, verse.osis, w.token_pos)}>{w.surface}</span>{:else}{w.surface}{/if}{' '}{/each}
      </p>
    {:else}
      <p>{verse.text}</p>
    {/if}
  </div>

  {#if wordsError}
    <p class="mt-1 text-[12px] text-rose-600 dark:text-rose-400">{wordsError}</p>
  {/if}

  <!-- one quiet line of numbers, only in the detailed view -->
  {#if $depth === 'technical'}
    <p class="mt-2 font-mono text-[11px] text-slate-400">
      {#if hit.rrf_breakdown}
        RRF {hit.score}{#if hit.vector_cosine} · cos {hit.vector_cosine}{/if}
        · {$lang === 'hu' ? 'vers' : 'verse'} {$fusionWeights.verse}× #{hit.rrf_breakdown.verse_rank ?? '–'}
        · {$lang === 'hu' ? 'ablak' : 'window'} {$fusionWeights.window}× #{hit.rrf_breakdown.window_rank ?? '–'}
        · {$lang === 'hu' ? 'szakasz' : 'section'} {$fusionWeights.pericope}× #{hit.rrf_breakdown.pericope_rank ?? '–'}
      {:else}
        TF-IDF {hit.score}
      {/if}
    </p>
  {/if}

  {#if isEvalMode}
    <div class="mt-3 flex flex-wrap items-center gap-4 text-[12px] text-slate-500">
      <span>{$lang === 'hu' ? 'Értékelés:' : 'Judgment:'}</span>
      <button type="button" on:click={() => judge(verse.osis, 'primary')} class={userRating === 'primary' ? 'font-semibold text-emerald-600' : 'hover:text-emerald-600'}>
        {$lang === 'hu' ? 'elsődleges' : 'primary'}
      </button>
      <button type="button" on:click={() => judge(verse.osis, 'related')} class={userRating === 'related' ? 'font-semibold text-blue-600' : 'hover:text-blue-600'}>
        {$lang === 'hu' ? 'kapcsolódó' : 'related'}
      </button>
      <button type="button" on:click={() => judge(verse.osis, 'not_relevant')} class={userRating === 'not_relevant' ? 'font-semibold text-rose-600' : 'hover:text-rose-600'}>
        {$lang === 'hu' ? 'nem releváns' : 'not relevant'}
      </button>
    </div>
  {/if}
</article>
