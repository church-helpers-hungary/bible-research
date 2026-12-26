<script lang="ts">
  // What changed, newest first (data: $lib/changelog.ts). Linked from the footer.
  import { CHANGELOG } from '$lib/changelog';
  import { lang } from '$lib/stores';
  $: hu = $lang === 'hu';
  const MONTHS_HU = ['január', 'február', 'március', 'április', 'május', 'június', 'július', 'augusztus', 'szeptember', 'október', 'november', 'december'];
  const MONTHS_EN = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  const day = (d: string, hu: boolean) => {
    const [y, m, dd] = d.split('-').map(Number);
    return hu ? `${y}. ${MONTHS_HU[m - 1]} ${dd}.` : `${dd} ${MONTHS_EN[m - 1]} ${y}`;
  };
</script>

<svelte:head><title>{hu ? 'Változások' : 'Changelog'} | Biblialexikon</title></svelte:head>

<div class="mx-auto w-full max-w-2xl px-5 pt-4 sm:px-8">
  <h1 class="font-reading text-[22px] font-semibold text-slate-900 dark:text-slate-100">{hu ? 'Változások' : 'Changelog'}</h1>
  <p class="mt-1 text-[13px] text-slate-500 dark:text-slate-400">
    {hu ? 'Mi változott a keresőben és az olvasóban, a legújabbal kezdve.' : 'What changed in the search and the reader, newest first.'}
  </p>

  {#each CHANGELOG as r}
    <section class="mt-6 border-t border-slate-100 pt-4 dark:border-slate-800">
      <p class="text-[11px] uppercase tracking-wide text-slate-400">{day(r.date, hu)}</p>
      <h2 class="font-reading mt-0.5 text-[18px] font-semibold leading-snug text-slate-900 dark:text-slate-100">{hu ? r.title.hu : r.title.en}</h2>
      {#if r.note}<p class="mt-1 text-[12px] text-amber-700 dark:text-amber-400">{hu ? r.note.hu : r.note.en}</p>{/if}
      <ul class="mt-2 list-disc space-y-1.5 pl-5 text-[14px] leading-relaxed text-slate-700 marker:text-slate-300 dark:text-slate-300 dark:marker:text-slate-600">
        {#each r.items as it}<li>{hu ? it.hu : it.en}</li>{/each}
      </ul>
      {#if r.gaps?.length}
        <h3 class="mt-3 text-[11px] uppercase tracking-wide text-slate-400">{hu ? 'Ismert hiányok' : 'Known gaps'}</h3>
        <ul class="mt-1 list-disc space-y-1 pl-5 text-[13px] leading-relaxed text-slate-500 marker:text-slate-300 dark:text-slate-400 dark:marker:text-slate-600">
          {#each r.gaps as g}<li>{hu ? g.hu : g.en}</li>{/each}
        </ul>
      {/if}
    </section>
  {/each}
</div>
