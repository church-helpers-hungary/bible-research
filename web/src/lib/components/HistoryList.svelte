<script lang="ts">
  // The reader's own past searches (kept only in this browser), shown in the word panel from the
  // footer link. Grouped by day; a search runs again with one tap; entries or all can be removed.
  import { userSearches, lang } from '$lib/stores';
  import { goto } from '$app/navigation';
  import { X } from 'lucide-svelte';
  import { closePanel } from '$lib/wordActions';
  import type { UserSearchRecord } from '$lib/types';

  $: hu = $lang === 'hu';

  function rerun(item: UserSearchRecord) {
    closePanel();
    if (item.lang !== $lang) $lang = item.lang;
    window.scrollTo({ top: 0 });
    goto(`/?q=${encodeURIComponent(item.query)}`);
  }

  function remove(item: UserSearchRecord) {
    $userSearches = $userSearches.filter((s) => !(s.query.trim() === item.query.trim() && s.lang === item.lang));
  }

  function clearHistory() {
    if (confirm(hu ? 'Törlöd az összes előzményt ebből a böngészőből?' : 'Delete all history from this browser?')) $userSearches = [];
  }

  function exportJSON() {
    const a = document.createElement('a');
    a.href = 'data:text/json;charset=utf-8,' + encodeURIComponent(JSON.stringify($userSearches, null, 2));
    a.download = `bible_search_history_${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
  }

  // the reader's own calendar day, not UTC (a search at 00:20 belongs to today)
  const dayKey = (d: Date) => `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
  function dayLabel(iso: string): string {
    const d = new Date(iso);
    const today = new Date();
    const yesterday = new Date(today.getTime() - 86400000);
    if (dayKey(d) === dayKey(today)) return hu ? 'Ma' : 'Today';
    if (dayKey(d) === dayKey(yesterday)) return hu ? 'Tegnap' : 'Yesterday';
    return d.toLocaleDateString(hu ? 'hu-HU' : 'en-GB', { year: 'numeric', month: 'long', day: 'numeric' });
  }
  const time = (iso: string) => new Date(iso).toLocaleTimeString(hu ? 'hu-HU' : 'en-GB', { hour: '2-digit', minute: '2-digit' });

  // the same question asked again shows once, at its latest time
  $: unique = $userSearches.filter((s, i, all) => all.findIndex((x) => x.query.trim() === s.query.trim() && x.lang === s.lang) === i);
  $: groups = unique.reduce<{ label: string; items: UserSearchRecord[] }[]>((acc, s) => {
    const label = dayLabel(s.timestamp);
    if (acc.at(-1)?.label === label) acc.at(-1)!.items.push(s);
    else acc.push({ label, items: [s] });
    return acc;
  }, []);
</script>

<h2 class="font-reading text-[22px] font-semibold leading-tight text-slate-900 dark:text-slate-50">{hu ? 'Előzmények' : 'History'}</h2>
<p class="mt-1 text-[12px] text-slate-400">{hu ? 'Csak ebben a böngészőben tárolva, sehová nem küldjük.' : 'Kept only in this browser and sent nowhere.'}</p>
<div class="mt-4">
  {#if !$userSearches.length}
    <p class="py-10 text-center text-[14px] text-slate-400">{hu ? 'Még nincs keresés.' : 'No searches yet.'}</p>
  {:else}
    {#each groups as g}
      <h3 class="mt-3 text-[11px] font-medium uppercase tracking-wider text-slate-400 first:mt-0">{g.label}</h3>
      <ul class="divide-y divide-slate-100 dark:divide-slate-800/70">
        {#each g.items as item (item.id)}
          <li class="group flex items-center gap-3">
            <button type="button" on:click={() => rerun(item)} class="flex min-w-0 flex-1 items-baseline gap-3 py-2.5 text-left">
              <span class="w-10 shrink-0 text-[12px] tabular-nums text-slate-400">{time(item.timestamp)}</span>
              <span class="font-reading min-w-0 flex-1 truncate text-[16px] text-slate-800 group-hover:text-amber-700 dark:text-slate-200 dark:group-hover:text-amber-400">{item.query}</span>
              {#if item.lang !== $lang}<span class="shrink-0 text-[11px] uppercase text-slate-400">{item.lang}</span>{/if}
            </button>
            <button type="button" on:click={() => remove(item)} class="shrink-0 p-1 text-slate-300 hover:text-rose-600 dark:text-slate-600 dark:hover:text-rose-400" aria-label={hu ? 'Törlés' : 'Remove'} title={hu ? 'Törlés' : 'Remove'}><X size={14} /></button>
          </li>
        {/each}
      </ul>
    {/each}
  {/if}

</div>
{#if $userSearches.length}
  <div class="mt-4 flex items-center justify-between gap-4 border-t border-slate-100 pt-3 text-[12px] dark:border-slate-800">
      <span class="text-slate-400">{hu ? `${unique.length} keresés` : `${unique.length} searches`}</span>
      <span class="flex gap-4">
        <button type="button" on:click={exportJSON} class="text-slate-500 hover:text-slate-900 dark:hover:text-slate-100">{hu ? 'letöltés (JSON)' : 'download (JSON)'}</button>
        <button type="button" on:click={clearHistory} class="text-rose-600 hover:text-rose-800 dark:text-rose-400">{hu ? 'mind törlése' : 'clear all'}</button>
      </span>
  </div>
{/if}
