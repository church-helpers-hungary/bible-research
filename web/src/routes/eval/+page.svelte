<script lang="ts">
  // Sample questions. The page opens on the list; picking one runs that single search and shows
  // the expected verses next to what came back, so each result can be judged by hand.
  // (The batch runner and its metrics were removed: measuring the whole set is a scripted job.)
  import { EVAL_QUESTIONS, search } from '$lib/api';
  import type { EvalQuestion, SearchResponse } from '$lib/types';
  import { lang, depth, localJudgments, fusionWeights, globalContextScope } from '$lib/stores';
  import VerseCard from '$lib/components/VerseCard.svelte';
  import TechnicalDetails from '$lib/components/TechnicalDetails.svelte';

  // filters
  let selectedLang: 'all' | 'hu' | 'en' = 'all';
  let selectedScope: 'all' | 'narrow' | 'broad' = 'all';
  let searchFilter = '';

  // the question in hand (null = the list is shown)
  let activeQuestion: EvalQuestion | null = null;
  let activeResponse: SearchResponse | null = null;
  let isRunning = false;
  let evalError: string | null = null;

  $: hu = $lang === 'hu';

  $: filteredQuestions = EVAL_QUESTIONS.filter((q) => {
    if (selectedLang !== 'all' && q.lang !== selectedLang) return false;
    if (selectedScope !== 'all' && q.scope !== selectedScope) return false;
    if (searchFilter) {
      const s = searchFilter.toLowerCase();
      return (
        q.query.toLowerCase().includes(s) ||
        String(q.id).toLowerCase().includes(s) ||
        q.expected_verses.some((v) => v.toLowerCase().includes(s))
      );
    }
    return true;
  });

  async function selectQuestion(q: EvalQuestion) {
    activeQuestion = q;
    activeResponse = null;
    isRunning = true;
    evalError = null;
    window.scrollTo({ top: 0 });
    try {
      activeResponse = await search({ q: q.query, lang: q.lang, fusion: $fusionWeights });
    } catch (e: any) {
      evalError = e?.message || (hu ? 'A keresés nem sikerült.' : 'The search failed.');
    } finally {
      isRunning = false;
    }
  }

  function backToList() {
    activeQuestion = null;
    activeResponse = null;
    evalError = null;
  }

  // step through the filtered questions
  $: activeIndex = activeQuestion ? filteredQuestions.findIndex((q) => q.id === activeQuestion?.id) : -1;
  function step(delta: number) {
    if (!filteredQuestions.length) return;
    selectQuestion(filteredQuestions[(Math.max(activeIndex, 0) + delta + filteredQuestions.length) % filteredQuestions.length]);
  }

  function handleJudge(event: CustomEvent<{ osis: string; rating: 'primary' | 'related' | 'not_relevant' }>) {
    if (!activeQuestion) return;
    const { osis, rating } = event.detail;
    $localJudgments[`${activeQuestion.id}_${osis}`] = {
      question_id: activeQuestion.id as any,
      run_id: 'bge-m3',
      verse_osis: osis,
      rating,
      source: 'own',
      timestamp: new Date().toISOString()
    };
    $localJudgments = { ...$localJudgments };
  }

  // the judgements made in this browser, with the questions, as CSV
  $: judgedCount = Object.keys($localJudgments).length;
  function exportCSV() {
    let csv = 'question_id,lang,tag,question,expected_verses,primary_verses,related_verses,owner_review,user_judgments\n';
    for (const q of EVAL_QUESTIONS) {
      const judged = Object.entries($localJudgments)
        .filter(([k]) => k.startsWith(`${q.id}_`))
        .map(([, v]) => `${v.verse_osis}:${v.rating}`)
        .join('|');
      csv +=
        [
          q.id,
          q.lang,
          q.scope,
          `"${q.query.replace(/"/g, '""')}"`,
          `"${q.expected_verses.join(';')}"`,
          `"${(q.primary_verses || []).join(';')}"`,
          `"${(q.related_verses || []).join(';')}"`,
          q.status,
          `"${judged}"`
        ].join(',') + '\n';
    }
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8;' }));
    a.download = `eval_judgments_${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
  }

  const scopeLabels: { id: 'verse' | 'window' | 'pericope'; hu: string; en: string }[] = [
    { id: 'verse', hu: 'vers', en: 'verse' },
    { id: 'window', hu: '±1', en: '±1' },
    { id: 'pericope', hu: 'szakasz', en: 'section' }
  ];
  const link = 'transition hover:text-slate-900 dark:hover:text-slate-100';
</script>

<div class="mx-auto w-full max-w-2xl px-5 pt-4 sm:px-8">
  {#if !activeQuestion}
    <!-- the sample questions -->
    <h1 class="font-reading text-[22px] text-slate-900 dark:text-slate-100">{hu ? 'Mintakérdések' : 'Sample questions'}</h1>
    <p class="mt-1 text-[13px] text-slate-400">
      {hu
        ? `${EVAL_QUESTIONS.length} ellenőrzött kérdés az elvárt versekkel. Válassz egyet: lefut a keresés, és a találatok mellett látod, mit vártunk.`
        : `${EVAL_QUESTIONS.length} reviewed questions with their expected verses. Pick one: the search runs and the results are shown next to what was expected.`}
    </p>

    <div class="mt-5 flex flex-wrap items-baseline gap-x-4 gap-y-2 border-b border-slate-200 pb-2 text-[13px] dark:border-slate-700">
      <input type="search" bind:value={searchFilter} placeholder={hu ? 'szűrés…' : 'filter…'} class="min-w-0 flex-1 bg-transparent text-base text-slate-900 placeholder:text-slate-300 focus:outline-none sm:text-[13px] dark:text-slate-100" />
      <select bind:value={selectedLang} class="bg-transparent text-base text-slate-500 focus:outline-none sm:text-[13px]">
        <option value="all">{hu ? 'minden nyelv' : 'all languages'}</option>
        <option value="hu">HU</option>
        <option value="en">EN</option>
      </select>
      <select bind:value={selectedScope} class="bg-transparent text-base text-slate-500 focus:outline-none sm:text-[13px]">
        <option value="all">{hu ? 'minden típus' : 'all types'}</option>
        <option value="narrow">narrow</option>
        <option value="broad">broad</option>
      </select>
    </div>

    <ul class="divide-y divide-slate-100 dark:divide-slate-800/70">
      {#each filteredQuestions as q (q.id)}
        <li>
          <button type="button" on:click={() => selectQuestion(q)} class="flex w-full items-baseline gap-3 py-2.5 text-left text-[15px] text-slate-600 transition hover:text-slate-900 dark:text-slate-300 dark:hover:text-white">
            <span class="w-10 shrink-0 font-mono text-[11px] text-slate-400">{q.id}</span>
            <span class="min-w-0 flex-1">{q.query}</span>
            <span class="shrink-0 text-[11px] uppercase text-slate-300 dark:text-slate-600">{q.lang}</span>
          </button>
        </li>
      {:else}
        <li class="py-6 text-[14px] text-slate-400">{hu ? 'Nincs ilyen kérdés.' : 'No matching question.'}</li>
      {/each}
    </ul>

    {#if judgedCount}
      <p class="mt-4 text-[12px] text-slate-400">
        {hu ? `${judgedCount} saját értékelés ebben a böngészőben ·` : `${judgedCount} own judgements in this browser ·`}
        <button type="button" on:click={exportCSV} class={link}>{hu ? 'letöltés (CSV)' : 'download (CSV)'}</button>
      </p>
    {/if}
  {:else}
    <!-- one question: the expected verses, then what the search returned -->
    <div class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 text-[13px] text-slate-400">
      <button type="button" on:click={backToList} class={link}>← {hu ? 'mintakérdések' : 'sample questions'}</button>
      <div class="flex items-baseline gap-3">
        <button type="button" on:click={() => step(-1)} class={link} aria-label={hu ? 'Előző' : 'Previous'}>‹</button>
        <span class="font-mono text-[12px] text-slate-600 dark:text-slate-300">{activeQuestion.id}</span>
        <button type="button" on:click={() => step(1)} class={link} aria-label={hu ? 'Következő' : 'Next'}>›</button>
        <span class="uppercase">{activeQuestion.lang}</span>
        <span>{activeQuestion.scope}</span>
      </div>
    </div>

    <h2 class="font-reading mt-4 text-[22px] leading-snug text-slate-900 dark:text-slate-100">{activeQuestion.query}</h2>

    <div class="mt-3 space-y-1 text-[12px] leading-relaxed">
      {#if (activeQuestion.primary_verses || []).length}
        <p class="text-slate-400">
          {hu ? 'elsődleges:' : 'primary:'}
          <span class="font-mono text-emerald-600 dark:text-emerald-400">{(activeQuestion.primary_verses || []).join(' · ')}</span>
        </p>
      {/if}
      {#if (activeQuestion.related_verses || []).length}
        <p class="text-slate-400">
          {hu ? 'kapcsolódó:' : 'related:'}
          <span class="font-mono text-blue-600 dark:text-blue-400">{(activeQuestion.related_verses || []).join(' · ')}</span>
        </p>
      {/if}
      {#if activeQuestion.review_note}
        <p class="italic text-slate-400">{activeQuestion.review_note}</p>
      {/if}
    </div>

    {#if evalError}
      <p class="mt-6 text-[13px] text-rose-600 dark:text-rose-400">{evalError}</p>
    {:else if isRunning}
      <p class="mt-8 text-[14px] text-slate-300 dark:text-slate-600">…</p>
    {:else if activeResponse}
      {#if $depth === 'technical'}
        <div class="mt-5"><TechnicalDetails response={activeResponse} /></div>
      {/if}

      <div class="mt-6 flex items-baseline justify-between text-[12px] text-slate-400">
        <span>{activeResponse.hits.length} {hu ? 'találat' : 'hits'}</span>
        <span class="flex items-baseline gap-3">
          {#each scopeLabels as sc}
            <button type="button" on:click={() => ($globalContextScope = sc.id)} class="{link} {$globalContextScope === sc.id ? 'font-semibold text-slate-900 dark:text-slate-100' : ''}">
              {hu ? sc.hu : sc.en}
            </button>
          {/each}
        </span>
      </div>

      <div class="divide-y divide-slate-100 dark:divide-slate-800/70">
        {#each activeResponse.hits as hit (activeQuestion.id + hit.verse.osis)}
          {@const key = `${activeQuestion.id}_${hit.verse.osis}`}
          <VerseCard
            {hit}
            isEvalMode={true}
            expectedStatus={activeQuestion.primary_verses?.includes(hit.verse.osis) ? 'primary' : activeQuestion.related_verses?.includes(hit.verse.osis) ? 'related' : null}
            userRating={$localJudgments[key]?.rating || null}
            primaryVerses={activeQuestion.primary_verses || []}
            relatedVerses={activeQuestion.related_verses || []}
            allJudgments={$localJudgments}
            activeQuestionId={activeQuestion.id}
            on:judge={handleJudge}
          />
        {/each}
      </div>
    {/if}
  {/if}
</div>
