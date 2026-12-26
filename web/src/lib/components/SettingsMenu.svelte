<script lang="ts">
  // The gear (top right): opens the reading settings in the word panel.
  import { Settings } from 'lucide-svelte';
  import { lang, isWordPanelOpen, panelView, selectedWord, selectedEntity } from '$lib/stores';
  import { openPanelView } from '$lib/wordActions';
  $: on = $isWordPanelOpen && $panelView === 'settings' && !$selectedWord && !$selectedEntity;
</script>

<button
  type="button"
  on:click={() => openPanelView('settings')}
  aria-pressed={on}
  aria-label={$lang === 'hu' ? 'Beállítások' : 'Settings'}
  title={$lang === 'hu' ? 'Beállítások' : 'Settings'}
  class="flex items-center p-2 transition hover:text-slate-900 dark:hover:text-slate-100 sm:p-0 {on ? 'text-slate-900 dark:text-slate-100' : ''}"
>
  <Settings size={18} strokeWidth={1.6} />
</button>
