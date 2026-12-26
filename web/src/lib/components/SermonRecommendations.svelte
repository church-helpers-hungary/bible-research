<script lang="ts">
  // Sermons closely related to the question, shown under the Bible results. The API only sends
  // sermons above a high similarity bar, so this block is often absent.
  import type { SermonRecommendation } from '$lib/types';
  import { lang } from '$lib/stores';
  import { ExternalLink } from 'lucide-svelte';

  export let items: SermonRecommendation[] = [];
  export let bare = false; // inside the sermon modal: no top rule and heading
  $: hu = $lang === 'hu';
  let open: Record<string, boolean> = {};

  const year = (d: string | null) => (d && /^\d{4}/.test(d) ? d.slice(0, 4) : '');
  const short = (t: string) => (t.length > 280 ? t.slice(0, 280).replace(/\s+\S*$/, '') + '…' : t);
</script>

{#if items.length}
  <section id={bare ? undefined : 'sermons'} class={bare ? '' : 'mt-8 scroll-mt-4 border-t border-slate-100 pt-5 dark:border-slate-800/70'} aria-label={hu ? 'Kapcsolódó prédikációk' : 'Related sermons'}>
    {#if !bare}<h2 class="text-[11px] font-medium uppercase tracking-wider text-slate-400">{hu ? 'Kapcsolódó prédikációk' : 'Related sermons'}</h2>{/if}
    <div class="{bare ? '' : 'mt-3'} space-y-4">
      {#each items as s (s.sermon_id)}
        <article class="text-[13px]">
          <div>
            {#if s.url}
              <!-- opens the church's site in a new tab: the icon says it leaves the app -->
              <a href={s.url} target="_blank" rel="noopener noreferrer" title={hu ? 'Megnyitás új lapon (külső oldal)' : 'Opens in a new tab (external site)'} class="font-reading text-[16px] font-semibold text-slate-800 underline decoration-dotted decoration-cyan-700/50 underline-offset-4 hover:text-amber-700 dark:text-slate-200 dark:hover:text-amber-400">{s.title ?? '—'}<ExternalLink size={13} strokeWidth={1.8} class="ml-1 inline-block align-[-1px] text-slate-400" aria-hidden="true" /><span class="sr-only">{hu ? ' (külső oldal, új lapon nyílik)' : ' (external site, opens in a new tab)'}</span></a>
            {:else}
              <span class="font-reading text-[16px] font-semibold text-slate-800 dark:text-slate-200">{s.title ?? '—'}</span>
            {/if}
          </div>
          <div class="mt-0.5 text-[12px] text-slate-500 dark:text-slate-400">
            {s.author}{#if year(s.date)} · {year(s.date)}{/if}{#if s.bible_references.length} · {s.bible_references.join('; ')}{/if}{#if s.machine_translated} · <span class="text-slate-400">{hu ? 'gépi fordítás' : 'machine translation'}</span>{/if}{#if s.lang === 'en' && hu} · <span class="text-slate-400">angol</span>{/if}
          </div>
          <button type="button" class="mt-1.5 block text-left font-reading text-[14px] leading-relaxed text-slate-600 dark:text-slate-300" on:click={() => (open[s.sermon_id] = !open[s.sermon_id])} aria-expanded={!!open[s.sermon_id]}>
            {open[s.sermon_id] ? s.snippet : short(s.snippet)}
          </button>
        </article>
      {/each}
    </div>
  </section>
{/if}
