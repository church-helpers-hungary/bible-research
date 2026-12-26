<script lang="ts">
  // A short line at the top of the results when sermons match the question: it opens them in the
  // word panel (side column / bottom sheet), so the reader does not have to scroll past every passage.
  import type { SermonRecommendation } from '$lib/types';
  import { lang, panelSermons } from '$lib/stores';
  import { openPanelView } from '$lib/wordActions';
  import { BookOpenText } from 'lucide-svelte';

  export let items: SermonRecommendation[] = [];
  $: hu = $lang === 'hu';
  $: label = hu ? `${items.length} kapcsolódó prédikáció` : `${items.length} related sermon${items.length > 1 ? 's' : ''}`;
  function show() {
    $panelSermons = items;
    openPanelView('sermons');
  }
</script>

{#if items.length}
  <button
    type="button"
    on:click={show}
    class="mt-3 inline-flex items-center gap-1.5 py-1 text-[12px] text-slate-400 transition hover:text-slate-900 dark:hover:text-slate-100"
  >
    <BookOpenText size={14} strokeWidth={1.6} aria-hidden="true" />{label} →
  </button>
{/if}
