<script lang="ts">
  // One verse as stacked words (interlinear): the translation's word, then (if asked) its English
  // meaning and the original Greek/Hebrew word. Words that share one original word show the lower
  // lines only under the last of them. Every tagged word opens the word panel.
  import type { WordToken } from '$lib/types';
  import { getVerseWordsCached } from '$lib/api';
  import { interlinearLines, selectedWord, selectedEntity } from '$lib/stores';
  import { openToken } from '$lib/wordActions';

  export let osis: string;
  export let translation: string;
  export let fallback = ''; // the plain text, shown while loading or if the words cannot be loaded
  export let num: number | null = null; // verse number, shown first

  let words: WordToken[] | null = null;
  let failed = false;
  let error: string | null = null;
  let loadedFor = '';
  $: if (osis + translation !== loadedFor) load();
  async function load() {
    const key = (loadedFor = osis + translation);
    words = null;
    failed = false;
    try {
      const v = await getVerseWordsCached(osis, translation);
      if (key === loadedFor) words = v.words ?? [];
    } catch {
      if (key === loadedFor) failed = true;
    }
  }

  $: english = translation === 'bsb' || translation === 'kjv'; // the English line would repeat the text
  $: showGloss = $interlinearLines.gloss && !english;
  $: showOrig = $interlinearLines.orig;
  const on = (w: WordToken) =>
    (w.entity ? $selectedEntity?.id === w.entity : !!w.strong && $selectedWord?.strong === w.strong) ? 'word-on' : '';
  async function open(w: WordToken) {
    error = await openToken({ strong: w.strong, pos: w.token_pos, entity: w.entity }, osis, translation);
  }
</script>

{#if words && words.length}
  <span class="flex flex-wrap items-start gap-x-3 gap-y-2">
    {#if num != null}<sup class="select-none pt-3 font-sans text-[10px] font-medium text-slate-400">{num}</sup>{/if}
    {#each words as w, i}
      {@const sameAsNext = i < words.length - 1 && w.token_pos != null && words[i + 1].token_pos === w.token_pos}
      <svelte:element
        this={w.strong || w.entity ? 'button' : 'span'}
        type={w.strong || w.entity ? 'button' : undefined}
        on:click={() => (w.strong || w.entity) && open(w)}
        class="flex flex-col items-start rounded-[3px] text-left {w.strong || w.entity ? 'cursor-pointer hover:bg-amber-50 dark:hover:bg-amber-500/10' : ''} {on(w)}"
        title={w.orig?.translit || ''}
      >
        <span class="leading-7">{w.surface}</span>
        {#if showGloss}
          <span class="min-h-[1rem] font-sans text-[12px] italic leading-4 text-slate-400">{!sameAsNext && w.en ? w.en : ''}</span>
        {/if}
        {#if showOrig}
          <span class="font-greek min-h-[1.25rem] text-[15px] leading-5 text-amber-700 dark:text-amber-400" dir={w.strong?.startsWith('H') ? 'rtl' : 'ltr'}>{!sameAsNext && w.orig ? w.orig.surface : ''}</span>
        {/if}
      </svelte:element>
    {/each}
  </span>
  {#if error}<span class="block font-sans text-[12px] text-rose-600 dark:text-rose-400">{error}</span>{/if}
{:else}
  <span class={failed ? '' : 'text-slate-400'}>{#if num != null}<sup class="mr-1 select-none font-sans text-[10px] font-medium text-slate-400">{num}</sup>{/if}{fallback}</span>
{/if}
