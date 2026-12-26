<script lang="ts">
  import SearchBar from '$lib/components/SearchBar.svelte';
  import PassageResult from '$lib/components/PassageResult.svelte';
  import TechnicalDetails from '$lib/components/TechnicalDetails.svelte';
  import NameCard from '$lib/components/NameCard.svelte';
  import NamedPassages from '$lib/components/NamedPassages.svelte';
  import SermonRecommendations from '$lib/components/SermonRecommendations.svelte';
  import SermonLink from '$lib/components/SermonLink.svelte';
  import SearchModeBar from '$lib/components/SearchModeBar.svelte';
  import WordCard from '$lib/components/WordCard.svelte';
  import { lang, depth, searchLoading, searchResults, searchError, userSearches, fusionWeights, searchMode } from '$lib/stores';
  import { search, getNames, type RouteDecision } from '$lib/api';
  import type { UserSearchRecord, NameMatch, GraphAnswer, GraphPerson } from '$lib/types';

  import { page } from '$app/state';
  import { goto } from '$app/navigation';
  import { afterNavigate } from '$app/navigation';

  let currentQuery = '';
  // The search is in the URL (/?q=...): it can be shared and reloaded, and Back returns to the
  // previous search. After a navigation run what the URL asks for, unless it is already shown.
  let searched = '';
  afterNavigate((nav) => {
    if (!nav.to || nav.to.url.pathname !== '/') return;
    const q = (nav.to.url.searchParams.get('q') ?? '').trim();
    if (q === searched) return;
    if (q) runSearch(q);
    else clearAll();
  });
  function setQueryUrl(q: string) {
    const url = new URL(window.location.href);
    if (q) url.searchParams.set('q', q);
    else url.searchParams.delete('q');
    if (url.href !== window.location.href) goto(url, { reset: false, state: page.state });
  }

  function handleSearch(event: CustomEvent<{ query: string }>) {
    window.scrollTo({ top: 0 }); // a new search starts at the top, also when picked from the examples below
    setQueryUrl(event.detail.query.trim());
    return runSearch(event.detail.query);
  }

  async function runSearch(q: string) {
    currentQuery = q;
    searched = q.trim();
    $searchResults = null; // the previous results go away at once
    $searchLoading = true;
    $searchError = null;
    loadNames(q);
    try {
      const res = await search({ q, lang: $lang, fusion: $fusionWeights });
      $searchResults = res;
      const item: UserSearchRecord = {
        id: Math.random().toString(36).substring(2, 9),
        timestamp: new Date().toISOString(),
        query: q,
        lang: $lang,
        results: res.hits.map((h) => ({ osis: h.verse.osis, ref: h.verse.ref, text: h.verse.text }))
      };
      // asked again (or reloaded): the old entry moves to the top instead of repeating
      const same = (s: UserSearchRecord) => s.query.trim() === item.query.trim() && s.lang === item.lang;
      $userSearches = [item, ...$userSearches.filter((s) => !same(s))].slice(0, 50);
    } catch (err: any) {
      $searchResults = null;
      $searchError = err?.message || ($lang === 'hu' ? 'Keresési hiba történt.' : 'The search failed.');
    } finally {
      $searchLoading = false;
    }
  }

  // names in the query (people, places): asked from the graph next to the search, shown above
  // the results; if the graph is down the card simply does not appear
  let names: NameMatch[] = [];
  let suggestions: GraphPerson[] = []; // people / places / events the question describes without naming
  let answer: GraphAnswer | null = null; // the box the router agreed to (auto mode)
  let graphAnswer: GraphAnswer | null = null; // whatever the graph found (graph mode)
  let route: RouteDecision | null = null; // what the router recognised
  let namesFor = '';
  async function loadNames(q: string) {
    const key = q + $lang;
    namesFor = key;
    names = [];
    suggestions = [];
    answer = null;
    graphAnswer = null;
    route = null;
    try {
      const res = await getNames(q, $lang === 'hu' ? 'rk2011' : 'bsb');
      if (namesFor === key) {
        names = res.names;
        suggestions = res.suggestions ?? [];
        answer = res.answer ?? null;
        graphAnswer = res.graph_answer ?? null;
        route = res.route ?? null;
      }
    } catch {
      /* no graph: no card */
    }
  }

  function clearAll() {
    searched = '';
    setQueryUrl('');
    names = [];
    suggestions = [];
    answer = null;
    graphAnswer = null;
    route = null;
    currentQuery = '';
    $searchResults = null;
    $searchError = null;
  }

  // switching HU/EN re-runs the current search in the other language, so the results change too
  let shownLang = $lang;
  $: if ($lang !== shownLang) {
    shownLang = $lang;
    if (currentQuery.trim() && $searchResults) handleSearch(new CustomEvent('search', { detail: { query: currentQuery.trim() } }));
  }

  $: passages = $searchResults?.passages ?? [];
  $: started = !!$searchResults || $searchLoading || !!$searchError;

  // what the chosen mode shows: auto = the router's decision; text = passages only; graph = all the
  // graph found. In auto, a passage question ("Hol idézi Pál ...") gets no name card either.
  // A reference or Strong's number ("John 3:16": "John" is also a name) never gets graph extras.
  $: exact = $searchResults?.route === 'reference' || $searchResults?.route === 'lexicon';
  $: shownAnswer = exact || $searchMode === 'text' ? null : $searchMode === 'graph' ? graphAnswer : answer;
  $: shownNames = exact || $searchMode === 'text' ? [] : $searchMode === 'auto' && route?.intent === 'topic' ? [] : names;
</script>

<div class="mx-auto w-full max-w-2xl px-5 sm:px-8 {started ? 'pt-4' : 'pt-[8vh] pb-12'}">
  <SearchBar bind:query={currentQuery} showExamples={!started} on:search={handleSearch} on:clear={clearAll} />

  {#if started}
    <SearchModeBar {route} searchRoute={$searchResults?.route ?? null} hasGraph={!!graphAnswer || names.length > 0} />
    {#if $searchResults?.route === 'lexicon' && /^[GH]\d+[A-Za-z]?$/i.test($searchResults.query?.trim() ?? '')}
      <WordCard strong={$searchResults.query.trim().toUpperCase()} osis={$searchResults.passages?.[0]?.anchor_osis ?? ''} />
    {/if}
    <NameCard names={shownNames} answer={shownAnswer} suggestions={exact || $searchMode === 'text' || shownAnswer ? [] : suggestions} translation={$lang === 'hu' ? 'rk2011' : 'bsb'} />
    {#if !exact && !$searchLoading && $searchMode !== 'graph'}
      <NamedPassages items={$searchResults?.named_passages ?? []} translation={$lang === 'hu' ? 'rk2011' : 'bsb'} />
    {/if}
  {/if}

  {#if $searchError}
    <p class="mt-6 text-[14px] text-rose-600 dark:text-rose-400">{$searchError}</p>
  {/if}

  {#if $searchLoading}
    <p class="mt-8 text-[14px] text-slate-300 dark:text-slate-600">…</p>
  {:else if $searchResults}
    {#if $searchMode !== 'graph'}
      <SermonLink items={$searchResults.sermon_recommendations ?? []} />
    {/if}
    {#if $depth === 'technical'}
      <div class="mt-5"><TechnicalDetails response={$searchResults} /></div>
    {/if}

    {#if passages.length === 0}
      <p class="mt-8 text-[14px] text-slate-400">{$lang === 'hu' ? 'Nincs találat.' : 'Nothing found.'}</p>
    {:else}
      <div class="mt-3 divide-y divide-slate-100 dark:divide-slate-800/70">
        {#each passages as passage (passage.anchor_osis + passage.view)}
          <PassageResult {passage} />
        {/each}
      </div>
    {/if}
    {#if $searchMode !== 'graph'}
      <SermonRecommendations items={$searchResults.sermon_recommendations ?? []} />
    {/if}
  {/if}
</div>
