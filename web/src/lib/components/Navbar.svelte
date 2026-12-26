<script lang="ts">
  import { lang, searchResults, searchError } from '$lib/stores';
  import SettingsMenu from './SettingsMenu.svelte';
  import { page } from '$app/state';
  import { goto } from '$app/navigation';
  let q = '';
  let field: HTMLInputElement;
  // Enter / the phone keyboard's OK-Search key always searches (text read from the field itself)
  function go() {
    const text = (field?.value ?? q).trim();
    if (!text) return;
    field?.blur();
    goto(`/?q=${encodeURIComponent(text)}`);
  }
  function onKeydown(e: KeyboardEvent) {
    if (e.key === 'Enter' && !e.isComposing) {
      e.preventDefault();
      go();
    }
  }
  const on = (cond: boolean) => (cond ? 'text-slate-900 dark:text-slate-100' : '');
  import { createEventDispatcher } from 'svelte';
  const dispatch = createEventDispatcher();
</script>

<header class="mx-auto flex w-full max-w-5xl flex-wrap items-baseline justify-between gap-x-4 gap-y-1 px-5 py-4 text-[13px] sm:px-8">
  <a href="/" on:click={() => { $searchResults = null; $searchError = null; }} class="font-reading text-[15px] font-semibold text-slate-900 dark:text-slate-100">
    {$lang === 'hu' ? 'Biblialexikon' : 'Bible Lexicon'}
    <span class="ml-1 align-top font-sans text-[10px] font-normal uppercase tracking-wide text-slate-400">beta</span>
  </a>

  {#if page.url.pathname !== '/'}
    <form action="/" role="search" on:submit|preventDefault={go} class="order-last mt-2 flex w-full items-center gap-3 border-b border-slate-300 pb-2 focus-within:border-slate-900 dark:border-slate-700 sm:order-none sm:mt-0 sm:w-64 sm:gap-2 sm:border-slate-200 sm:pb-1">
      <input type="search" bind:this={field} bind:value={q} on:keydown={onKeydown} enterkeyhint="search" autocomplete="off" placeholder={$lang === 'hu' ? 'Keresés…' : 'Search…'} class="w-full bg-transparent py-1 text-[20px] text-slate-900 sm:py-0 sm:text-[14px] placeholder:text-slate-400 focus:outline-none dark:text-slate-100 [&::-webkit-search-cancel-button]:hidden" />
      <button type="submit" class="px-1 py-2 text-[15px] text-slate-500 hover:text-slate-900 dark:hover:text-slate-100 sm:p-0 sm:text-[12px] sm:text-slate-400">{$lang === 'hu' ? 'keres' : 'go'}</button>
    </form>
  {/if}

  <nav class="flex flex-wrap items-baseline gap-x-1 text-[15px] text-slate-400 sm:gap-x-4 sm:text-[13px] [&>a]:px-2 [&>a]:py-2 [&>button]:px-2 [&>button]:py-2 sm:[&>a]:p-0 sm:[&>button]:p-0">
    <a href="/" on:click={() => { $searchResults = null; $searchError = null; }} class="transition hover:text-slate-900 dark:hover:text-slate-100 {on(page.url.pathname === '/')}">{$lang === 'hu' ? 'keresés' : 'search'}</a>
    <a href="/read" class="transition hover:text-slate-900 dark:hover:text-slate-100 {on(page.url.pathname.startsWith('/read'))}">{$lang === 'hu' ? 'olvasó' : 'reader'}</a>
    <a href="/eval" class="transition hover:text-slate-900 dark:hover:text-slate-100">{$lang === 'hu' ? 'mintakérdések' : 'sample questions'}</a>
    <button type="button" on:click={() => ($lang = $lang === 'hu' ? 'en' : 'hu')} class="font-medium uppercase transition hover:text-slate-900 dark:hover:text-slate-100" title="HU / EN">
      {$lang}
    </button>
    <SettingsMenu />
  </nav>
</header>
