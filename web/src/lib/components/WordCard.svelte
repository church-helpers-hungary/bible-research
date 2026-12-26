<script lang="ts">
  // A Strong's number was searched (G2478): the word itself goes above the verses, one tap from
  // its word study. The verses below are where it occurs.
  import { getWordDetails } from '$lib/api';
  import { lang } from '$lib/stores';
  import { openWord } from '$lib/wordActions';
  import type { WordDetails } from '$lib/types';

  export let strong: string;
  export let osis = ''; // the first verse found, so the word study opens with a verse of its own

  let word: WordDetails | null = null;
  let loadedFor = '';
  let error: string | null = null;
  $: hu = $lang === 'hu';
  $: if (strong && strong !== loadedFor) load(strong);

  async function load(s: string) {
    loadedFor = s;
    word = null;
    try {
      const w = await getWordDetails(s);
      if (loadedFor === s) word = w;
    } catch {
      /* no card */
    }
  }
  async function open() {
    error = await openWord(strong, osis);
  }
</script>

{#if word}
  <button type="button" on:click={open} class="group mt-4 block w-full rounded-lg border border-slate-200 px-4 py-3 text-left transition hover:border-amber-300 dark:border-slate-800 dark:hover:border-amber-700">
    <div class="flex items-baseline gap-3">
      <span class="font-greek text-[22px] leading-tight text-slate-900 dark:text-slate-50">{word.lemma}</span>
      <span class="text-[13px] italic text-slate-500">{word.translit}</span>
      <span class="ml-auto font-mono text-[11px] text-slate-400">{word.strong}</span>
    </div>
    <div class="mt-1 text-[14px] text-slate-700 dark:text-slate-300">{(hu && word.gloss_hu) || word.gloss_en}</div>
    <div class="mt-1 text-[12px] text-slate-400">
      {hu ? `${word.total_occurrences} előfordulás · ${word.total_verses} versben` : `${word.total_occurrences} occurrences · in ${word.total_verses} verses`}
      <span class="ml-1 text-slate-500 underline decoration-dotted underline-offset-4 group-hover:text-amber-700 dark:group-hover:text-amber-400">{hu ? 'szótanulmány' : 'word study'} →</span>
    </div>
  </button>
  {#if error}<p class="mt-1 text-[12px] text-rose-600 dark:text-rose-400">{error}</p>{/if}
{/if}
