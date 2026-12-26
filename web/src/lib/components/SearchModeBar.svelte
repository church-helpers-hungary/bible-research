<script lang="ts">
  // One quiet line under the search box: what the router recognised, and a three-way switch
  // (auto / text / graph) so the person can override it. Changing the switch does not search
  // again: both answers are already loaded, the switch only decides what is shown.
  import { lang, searchMode, depth } from '$lib/stores';
  import type { RouteDecision } from '$lib/api';

  export let route: RouteDecision | null = null;
  export let searchRoute: string | null = null; // the search's own route: reference | lexicon | vector
  export let hasGraph = false; // the graph found something for this query

  $: hu = $lang === 'hu';
  const LABEL: Record<string, [string, string]> = {
    topic: ['téma, igehely-keresés', 'topic, passage search'],
    name_lookup: ['személy vagy hely', 'person or place'],
    relation: ['családi kapcsolat', 'family relation'],
    pair: ['két név együtt', 'two names together'],
    events: ['események', 'events'],
    word_study: ['szójelentés', 'word meaning'],
    reference: ['igehely', 'reference'],
    lexicon: ['Strong-szám', 'Strong’s number']
  };
  // a reference or Strong's number is exact: the search's own route says what it is
  $: recognised = searchRoute === 'reference' || searchRoute === 'lexicon' ? searchRoute : route?.intent;
  $: exact = searchRoute === 'reference' || searchRoute === 'lexicon';

  const modes: { id: 'auto' | 'text' | 'graph'; hu: string; en: string; tip: [string, string] }[] = [
    { id: 'auto', hu: 'automatikus', en: 'auto', tip: ['A felismert kérdéstípus dönt', 'The recognised question type decides'] },
    { id: 'text', hu: 'szöveg', en: 'text', tip: ['Csak igeszakaszok (vektoros keresés), gráf nélkül', 'Passages only (vector search), no graph'] },
    { id: 'graph', hu: 'gráf', en: 'graph', tip: ['Mindig mutassa, amit a tudásgráf talált', 'Always show what the knowledge graph found'] }
  ];
</script>

<div class="mt-2 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 text-[12px] text-slate-400">
  <span>
    {#if recognised}
      {hu ? 'felismerve:' : 'recognised:'}
      <span class="text-slate-600 dark:text-slate-300">{LABEL[recognised]?.[hu ? 0 : 1] ?? recognised}</span>
      {#if $depth === 'technical' && route && !exact}
        <span class="ml-1 font-mono text-[10px]">{route.score.toFixed(3)} · Δ{route.margin.toFixed(3)}</span>
      {/if}
    {/if}
  </span>
  {#if !exact}
    <span class="flex items-baseline gap-1" role="radiogroup" aria-label={hu ? 'Keresés módja' : 'Search mode'}>
      {#each modes as m, i}
        {#if i}<span class="text-slate-300 dark:text-slate-600">·</span>{/if}
        <button
          type="button"
          role="radio"
          aria-checked={$searchMode === m.id}
          title={m.tip[hu ? 0 : 1]}
          on:click={() => ($searchMode = m.id)}
          class="px-0.5 transition hover:text-slate-900 dark:hover:text-slate-100 {$searchMode === m.id ? 'font-semibold text-slate-900 dark:text-slate-100' : ''}"
          >{hu ? m.hu : m.en}</button
        >
      {/each}
    </span>
  {/if}
</div>
{#if $searchMode === 'graph' && !hasGraph && !exact}
  <p class="mt-1 text-[12px] text-slate-400">
    {hu ? 'A gráf ehhez a kérdéshez nem talált választ (nincs benne név, vagy ismert kapcsolat).' : 'The graph has no answer for this query (no name or known relation in it).'}
  </p>
{/if}
