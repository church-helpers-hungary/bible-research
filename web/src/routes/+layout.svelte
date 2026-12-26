<script lang="ts">
  import '../app.css';
  import Navbar from '$lib/components/Navbar.svelte';
  import WordPanel from '$lib/components/WordPanel.svelte';
  import { lang, isWordPanelOpen, wordPanelWidth, wordPanelHeight, userSearches } from '$lib/stores';

  $: historyCount = new Set($userSearches.map((s) => s.lang + '|' + s.query.trim())).size;

  // the popup (word, person, place, event) is part of the URL: after every navigation show what it says
  import { afterNavigate } from '$app/navigation';
  import { page } from '$app/state';
  import { syncPanelFromUrl, openPanelView } from '$lib/wordActions';
  afterNavigate((nav) => {
    if (nav.to) syncPanelFromUrl(nav.to.url, page.state.panel);
  });
</script>

<!-- When a word is open the page makes room for it: a third of the width on tablets and desktops,
     the lower part of the screen on phones. The text is never covered. -->
<div
  style="--pw: {$wordPanelWidth}px; --ph: {$wordPanelHeight}px"
  class="flex min-h-dvh flex-col {$isWordPanelOpen ? 'pb-[46vh] md:pb-0 md:pr-[var(--pw)]' : ''}"
>
  <Navbar />

  <main class="flex-1">
    <slot />
  </main>

  <footer class="mx-auto mt-6 flex w-full max-w-5xl flex-wrap items-baseline justify-between gap-x-6 gap-y-2 border-t border-slate-100 px-5 py-6 text-[12px] text-slate-400 dark:border-slate-800/70 sm:px-8">
    <button type="button" on:click={() => openPanelView('history')} class="py-1 transition hover:text-slate-900 dark:hover:text-slate-100">
      {$lang === 'hu' ? 'Előzmények' : 'History'}{#if historyCount}<span class="ml-1 tabular-nums text-slate-300 dark:text-slate-600">{historyCount}</span>{/if}
    </button>
    <a href="/changelog" class="py-1 transition hover:text-slate-900 dark:hover:text-slate-100">{$lang === 'hu' ? 'Változások' : 'Changelog'}</a>
    <span class="text-[11px] text-slate-300 dark:text-slate-600">
      bge-m3 · STEPBible · Károli
    </span>
  </footer>
</div>

<WordPanel />
