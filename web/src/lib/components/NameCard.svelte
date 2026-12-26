<script lang="ts">
  // The names in the query, above the results. One person or place: one line. A name several
  // people share ("Jakab"): one line each, commonest first. A click opens it in the side panel.
  import type { NameMatch, GraphAnswer, GraphPerson } from '$lib/types';
  import GraphAnswerView from './GraphAnswerView.svelte';
  import { lang, selectedEntity } from '$lib/stores';
  import { openEntity } from '$lib/wordActions';

  export let names: NameMatch[] = [];
  export let answer: GraphAnswer | null = null;
  // found by description, not by name ("aki elárulta Jézust"): offered as a guess
  export let suggestions: GraphPerson[] = [];
  export let translation = 'rk2011';

  let error: string | null = null;
  $: shown = answer ? names.filter((n) => n.candidates.length > 1) : names;
  $: hu = $lang === 'hu';

  const KIND_HU: Record<string, [string, string]> = {
    person: ['személy', 'személy'], place: ['hely', 'hely'], group: ['csoport', 'csoport'],
    event: ['esemény', 'esemény'], being: ['lény', 'lény'], other: ['név', 'név']
  };
  const KIND_EN: Record<string, [string, string]> = {
    person: ['person', 'people'], place: ['place', 'places'], group: ['group', 'groups'],
    event: ['event', 'events'], being: ['being', 'beings'], other: ['name', 'names']
  };
  function countLabel(n: NameMatch): string {
    const total = n.candidates.length + n.more;
    const kinds = new Set(n.candidates.map((c) => c.kind));
    const k = kinds.size === 1 ? [...kinds][0] : 'other';
    const [one, many] = (hu ? KIND_HU : KIND_EN)[k];
    return hu ? `${total} ${one} ezen a néven` : `${total} ${total === 1 ? one : many} with this name`;
  }

  async function open(id: string) {
    error = await openEntity(id, null, translation);
  }
</script>

{#if answer}
  <div class="mt-4">
    {#key answer}<GraphAnswerView {answer} {translation} />{/key}
  </div>
{/if}

{#if suggestions.length}
  <section class="mt-4 space-y-1 text-[13px]" aria-label={hu ? 'Talán erre gondolsz' : 'Perhaps you mean'}>
    {#each suggestions as c}
      <button type="button" on:click={() => open(c.id)} class="group block w-full text-left text-slate-500">
        <span class="mr-1.5 text-[11px] text-slate-400">{hu ? 'talán:' : 'perhaps:'}</span>
        <span class="font-reading text-[16px] font-semibold text-slate-800 underline decoration-dotted decoration-cyan-700/50 underline-offset-4 group-hover:text-amber-700 dark:text-slate-200 dark:group-hover:text-amber-400">{(hu && c.name_hu) || c.name_en}</span>
        {#if c.brief}<span class="ml-1.5">{(hu && c.brief_hu) || c.brief}</span>{/if}
        {#if c.verse_count}<span class="ml-1.5 whitespace-nowrap text-[11px] tabular-nums text-slate-400">{c.verse_count} {hu ? 'vers' : 'verses'}</span>{/if}
      </button>
    {/each}
  </section>
{/if}

<!-- under an answer only the names that could mean several people are listed (to pick another one) -->
{#if shown.length}
  <section class="mt-4 space-y-3 text-[13px]" aria-label={hu ? 'Nevek a kérdésben' : 'Names in the query'}>
    {#each shown as n}
      {#if n.candidates.length === 1}
        {@const c = n.candidates[0]}
        <button
          type="button"
          on:click={() => open(c.id)}
          class="group block w-full text-left {$selectedEntity?.id === c.id ? 'text-slate-900 dark:text-slate-100' : 'text-slate-500'}"
        >
          <span class="font-reading text-[16px] font-semibold text-slate-800 underline decoration-dotted decoration-cyan-700/50 underline-offset-4 group-hover:text-amber-700 dark:text-slate-200 dark:group-hover:text-amber-400">{(hu && c.name_hu) || c.name_en}</span>
          {#if c.brief}<span class="ml-1.5">{(hu && c.brief_hu) || c.brief}</span>{/if}
          <span class="ml-1.5 whitespace-nowrap text-[11px] tabular-nums text-slate-400">{c.verse_count} {hu ? 'vers' : 'verses'}</span>
        </button>
      {:else}
        <!-- boxed like the graph answer, in a cooler tint so the two read as different things -->
        <div class="rounded-md bg-sky-50/70 px-4 py-3 dark:bg-sky-950/25">
          <div class="text-slate-400">
            <span class="font-reading text-[16px] font-semibold text-slate-800 dark:text-slate-200">{n.word}</span>
            <span class="ml-1.5">{countLabel(n)}</span>
          </div>
          <ul class="mt-1.5 space-y-1">
            {#each n.candidates as c}
              <li>
                <button
                  type="button"
                  on:click={() => open(c.id)}
                  class="text-left transition hover:text-slate-900 dark:hover:text-slate-100 {$selectedEntity?.id === c.id ? 'font-semibold text-slate-900 dark:text-slate-100' : 'text-slate-600 dark:text-slate-400'}"
                >
                  {#if ((hu && c.name_hu) || c.name_en) !== n.word}<span class="mr-1 text-slate-800 dark:text-slate-200">{(hu && c.name_hu) || c.name_en}</span>{/if}{(hu && c.brief_hu) || c.brief || c.first_ref || ''}
                  <span class="ml-1 whitespace-nowrap text-[11px] tabular-nums text-slate-400">{c.verse_count} {hu ? 'vers' : 'verses'}</span>
                </button>
              </li>
            {/each}
            {#if n.more}<li class="text-[11px] text-slate-400">+ {n.more}</li>{/if}
          </ul>
        </div>
      {/if}
    {/each}
    {#if error}<p class="text-[12px] text-rose-600 dark:text-rose-400">{error}</p>{/if}
  </section>
{/if}
