<script lang="ts">
  // A passage known by a name ("A Hegyi beszéd"), shown above the results when the query is that
  // name. Each range links to its place in the reader.
  import type { NamedPassage } from '$lib/types';
  import { lang } from '$lib/stores';

  export let items: NamedPassage[] = [];
  export let translation = 'rk2011';
  $: hu = $lang === 'hu';

  function href(osis: string): string {
    const [b, c, v] = osis.split('.');
    return `/read/${b}/${c}?t=${translation}&v=${v}`;
  }
</script>

{#if items.length}
  <section class="mt-4 space-y-2 text-[13px]" aria-label={hu ? 'Nevezetes szakasz' : 'Named passage'}>
    {#each items as p (p.id)}
      <div>
        <span class="font-reading text-[16px] font-semibold text-slate-800 dark:text-slate-200">{p.name}</span>
        <span class="ml-1.5 text-[11px] text-slate-400">{hu ? 'nevezetes szakasz' : 'named passage'}</span>
        <div class="mt-0.5 flex flex-wrap gap-x-4 gap-y-1">
          {#each p.ranges as r}
            <a href={href(r.start)} class="text-slate-600 underline decoration-dotted decoration-cyan-700/50 underline-offset-4 hover:text-amber-700 dark:text-slate-300 dark:hover:text-amber-400">
              {r.ref}<span class="ml-1 text-[11px] tabular-nums text-slate-400 no-underline">{r.verses} {hu ? 'vers' : r.verses === 1 ? 'verse' : 'verses'}</span>
            </a>
          {/each}
        </div>
      </div>
    {/each}
  </section>
{/if}
