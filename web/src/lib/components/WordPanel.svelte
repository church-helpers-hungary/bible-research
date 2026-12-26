<script lang="ts">
  // Word study. Never covers the reading: on phones a bottom sheet over part of the page, on
  // tablets and desktops a side column of at most a third of the width. No backdrop.
  import { selectedWord, selectedWordOsis, isWordPanelOpen, wordPanelLoading, lang, wordPanelWidth, wordPanelHeight, selectedEntity, panelDepth, panelMaxDepth, panelView, panelSermons } from '$lib/stores';
  import SermonRecommendations from './SermonRecommendations.svelte';
  import HistoryList from './HistoryList.svelte';
  import SettingsPanel from './SettingsPanel.svelte';
  import Descriptions from './Descriptions.svelte';
  import { getWordOccurrences } from '$lib/api';
  import { closePanel as closeAll, panelBack, openWord } from '$lib/wordActions';
  import EntityView from './EntityView.svelte';
  import { bookShort, bookFull } from '$lib/bookAbbr';
  import type { WordOccurrence } from '$lib/types';

  let occurrences: WordOccurrence[] = [];
  let loadingOccurrences = false;
  let occurrencesError: string | null = null;

  $: books = $selectedWord ? Object.entries($selectedWord.distribution_by_book) : [];
  $: maxBookCount = Math.max(1, ...books.map(([, n]) => n as number));

  $: if ($selectedWord) fetchOccurrences($selectedWord.strong);
  else occurrences = [];

  async function fetchOccurrences(strong: string) {
    loadingOccurrences = true;
    occurrencesError = null;
    try {
      occurrences = await getWordOccurrences(strong, $selectedWordOsis ?? '');
    } catch (e: any) {
      occurrences = [];
      occurrencesError = e?.message || 'Az előfordulások nem tölthetők be.';
    } finally {
      loadingOccurrences = false;
    }
  }

  // --- resizing: drag the left edge (tablet/desktop) or the grab bar (phone); the button toggles a large size
  let dragging = false;
  let big = false;
  const clamp = (n: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, n));
  function startDrag(e: PointerEvent) {
    dragging = true;
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    e.preventDefault();
  }
  function onDrag(e: PointerEvent) {
    if (!dragging) return;
    if (window.matchMedia('(min-width: 768px)').matches) {
      $wordPanelWidth = Math.round(clamp(window.innerWidth - e.clientX, 280, window.innerWidth * 0.8));
    } else {
      $wordPanelHeight = Math.round(clamp(window.innerHeight - e.clientY, 160, window.innerHeight * 0.9));
    }
  }
  function endDrag() {
    dragging = false;
  }
  let smallSize = { w: 416, h: 360 };
  function toggleBig() {
    if (!big) {
      smallSize = { w: $wordPanelWidth, h: $wordPanelHeight };
      $wordPanelWidth = Math.round(window.innerWidth * 0.6);
      $wordPanelHeight = Math.round(window.innerHeight * 0.85);
    } else {
      $wordPanelWidth = smallSize.w;
      $wordPanelHeight = smallSize.h;
    }
    big = !big;
  }

  const closePanel = closeAll;

  // A sideways swipe on the popup moves through what was opened in it: left-to-right goes back to
  // the previous word or name, right-to-left forward again. The content follows the finger, and on
  // release it either slides out (and the next one slides in from the other side) or springs back.
  // Mostly-vertical moves are left to the sheet (it grows first, then the text scrolls).
  import { cubicOut } from 'svelte/easing';
  let swipe: { x: number; y: number; side: boolean | null } | null = null;
  let dragX = 0; // where the popup's content is, sideways
  let following = false; // the finger is moving it: no easing
  let leaving: ReturnType<typeof setTimeout> | null = null;
  const sheetEl0 = () => document.querySelector<HTMLElement>('[data-bottomsheet-sheet]');
  function swipeStart(e: TouchEvent) {
    const t = e.touches[0];
    swipe = e.touches.length === 1 && !leaving ? { x: t.clientX, y: t.clientY, side: null } : null;
  }
  function swipeMove(e: TouchEvent) {
    if (!swipe) return;
    const t = e.touches[0];
    const dx = t.clientX - swipe.x;
    const dy = t.clientY - swipe.y;
    if (swipe.side === null && Math.abs(dx) + Math.abs(dy) > 10) {
      swipe.side = Math.abs(dx) > 1.5 * Math.abs(dy);
    }
    if (!swipe.side) return;
    if (e.cancelable) e.preventDefault(); // the popup's content moves, not the page or the sheet
    e.stopPropagation();
    following = true;
    const canGo = dx > 0 ? $panelDepth > 1 : $panelDepth < $panelMaxDepth; // forward only after going back
    dragX = canGo ? dx : dx / 5; // nothing to go back to: only a small give
  }
  function swipeEnd(e: TouchEvent) {
    if (!swipe) return;
    const dx = e.changedTouches[0].clientX - swipe.x;
    const side = swipe.side;
    swipe = null;
    following = false;
    const back = dx > 0 && $panelDepth > 1;
    const forward = dx < 0 && $panelDepth < $panelMaxDepth;
    if (!side || Math.abs(dx) < 70 || (!back && !forward) || window.getSelection()?.toString()) {
      dragX = 0; // spring back
      return;
    }
    const width = (sheetEl0() ?? document.body).clientWidth || window.innerWidth;
    dragX = dx > 0 ? width : -width; // finish the move off screen, then show the next one
    leaving = setTimeout(() => {
      if (back) panelBack();
      else window.history.forward();
      // nothing came (no page to go forward to, or it failed): bring the old content back
      leaving = setTimeout(() => {
        leaving = null;
        dragX = 0;
      }, 900);
    }, 190);
  }
  // listeners that may call preventDefault must not be passive
  function swipeable(node: HTMLElement) {
    const cancel = () => {
      swipe = null;
      following = false;
      dragX = 0;
    };
    node.addEventListener('touchstart', swipeStart, { passive: true });
    node.addEventListener('touchmove', swipeMove, { passive: false });
    node.addEventListener('touchend', swipeEnd, { passive: true });
    node.addEventListener('touchcancel', cancel, { passive: true });
    return {
      destroy() {
        node.removeEventListener('touchstart', swipeStart);
        node.removeEventListener('touchmove', swipeMove);
        node.removeEventListener('touchend', swipeEnd);
        node.removeEventListener('touchcancel', cancel);
      }
    };
  }

  // A new word or name in the popup: start at its top, and slide in from the side it came from
  // (from the right when going deeper, from the left when going back).
  import { tick } from 'svelte';
  import { fly } from 'svelte/transition';
  let bodyEl: HTMLElement | null = null;
  let contentKey = '';
  let slideFrom = 1;
  let lastDepth = 0;
  $: nextKey = $selectedEntity ? `e:${$selectedEntity.id}` : $selectedWord ? `w:${$selectedWord.strong}:${$selectedWordOsis}` : $panelView ? `v:${$panelView}` : '';
  $: if (nextKey !== contentKey) {
    slideFrom = contentKey && nextKey ? ($panelDepth < lastDepth ? -1 : 1) : 0;
    contentKey = nextKey;
    lastDepth = $panelDepth;
    if (leaving) clearTimeout(leaving);
    leaving = null;
    dragX = 0;
    tick().then(() => {
      // the panel's own scroll boxes only, never the page behind it
      for (let el = bodyEl?.parentElement; el && el !== document.body; el = el.parentElement) if (el.scrollTop > 0) el.scrollTop = 0;
    });
  }
  $: slideWidth = typeof window === 'undefined' ? 360 : Math.min(window.innerWidth, 480);

  $: sourceNote = !$selectedWord?.is_machine_hu
    ? ''
    : $selectedWord.gloss_hu_source === 'aligned'
      ? $lang === 'hu' ? 'így fordítja az RK2011 (gépi illesztés)' : 'as rendered in RK2011 (machine-aligned)'
      : $selectedWord.gloss_hu_source === 'name'
        ? $lang === 'hu' ? 'névalak az RK2011-ből (gépi illesztés)' : 'name form from RK2011 (machine-aligned)'
        : $lang === 'hu' ? 'gépi fordítás' : 'machine-translated';
  import * as BottomSheet from '$lib/vendor/svelte-bottom-sheet'; // patched copy: follows the finger, snaps past 60%
  import { X, ChevronLeft } from 'lucide-svelte';
  import { onMount } from 'svelte';

  // Phones get a bottom sheet (snap points, swipe to close, follows the iOS toolbar); tablets and
  // desktops keep the resizable side column.
  let isDesktop = true;
  onMount(() => {
    const mq = window.matchMedia('(min-width: 768px)');
    const sync = () => (isDesktop = mq.matches);
    sync();
    mq.addEventListener('change', sync);
    return () => mq.removeEventListener('change', sync);
  });
</script>

<svelte:window on:keydown={(e) => e.key === 'Escape' && $isWordPanelOpen && closePanel()} />

{#snippet body()}
  {#key contentKey}
    <div bind:this={bodyEl} in:fly={{ x: slideFrom * slideWidth * 0.6, opacity: 0.2, duration: slideFrom ? 320 : 0, easing: cubicOut }} style="transform: translateX({dragX}px); transition: {following ? 'none' : 'transform 190ms cubic-bezier(0.32, 0.72, 0, 1)'};">
      {#if $wordPanelLoading && !$selectedWord && !$selectedEntity}
        <p class="py-6 text-sm text-slate-400">…</p>
      {:else if !$selectedEntity && !$selectedWord && $panelView === 'settings'}
        <SettingsPanel />
      {:else if !$selectedEntity && !$selectedWord && $panelView === 'history'}
        <HistoryList />
      {:else if !$selectedEntity && !$selectedWord && $panelView === 'sermons'}
        <h2 class="font-reading text-[22px] font-semibold leading-tight text-slate-900 dark:text-slate-50">{$lang === 'hu' ? 'Kapcsolódó prédikációk' : 'Related sermons'}</h2>
        <p class="mt-1 text-[12px] text-slate-400">{$lang === 'hu' ? 'A kérdéshez legjobban illő prédikációk.' : 'The sermons closest to the question.'}</p>
        <div class="mt-4"><SermonRecommendations items={$panelSermons} bare /></div>
      {:else if $selectedEntity}
        <EntityView />
      {:else if $selectedWord}
        <!-- the word -->
        <div class="flex items-start justify-between gap-3">
          <div class="min-w-0">
            <div class="font-greek text-[28px] leading-tight text-slate-900 dark:text-slate-50">
              {$selectedWord.lemma}
            </div>
            <div class="mt-1 text-[13px] text-slate-500">
              <span class="italic">{$selectedWord.translit}</span>
              <span class="ml-2 font-mono text-[11px] text-slate-400">{$selectedWord.strong}</span>
            </div>
          </div>
        </div>

        <!-- meaning -->
        <div class="mt-4">
          {#if $lang === 'hu'}
            {#if $selectedWord.gloss_hu}
              <p class="font-reading text-[19px] leading-snug text-slate-900 dark:text-slate-100">{$selectedWord.gloss_hu}</p>
            {/if}
            <p class="mt-1 text-[13px] text-slate-500">{$selectedWord.gloss_en}</p>
          {:else}
            <p class="font-reading text-[19px] leading-snug text-slate-900 dark:text-slate-100">{$selectedWord.gloss_en}</p>
          {/if}
          {#if sourceNote && $selectedWord.gloss_hu && $lang === 'hu'}
            <p class="mt-1 text-[11px] text-slate-400">{sourceNote}</p>
          {/if}
        </div>

        <!-- the original word at the place that was clicked -->
        {#if $selectedWord.here}
          {@const here = $selectedWord.here}
          <section class="mt-5 border-t border-slate-100 pt-3 dark:border-slate-800">
            <h4 class="text-[11px] uppercase tracking-wide text-slate-400">
              {$lang === 'hu' ? 'Az eredeti szöveg itt' : 'The original here'} · {here.ref}
            </h4>
            <p class="mt-1.5">
              <span class="font-greek text-[20px] text-slate-900 dark:text-slate-50" dir={$selectedWord.strong.startsWith('H') ? 'rtl' : 'ltr'}>{here.surface}</span>
              {#if here.translit}<span class="ml-2 text-[13px] italic text-slate-500">{here.translit}</span>{/if}
            </p>
            {#if here.parsing?.hu}
              <p class="mt-1 text-[13px] leading-snug text-slate-600 dark:text-slate-300">
                {$lang === 'hu' ? here.parsing.hu : here.parsing.en}
                <span class="ml-1 font-mono text-[10px] text-slate-400">{here.parsing.code}</span>
              </p>
            {/if}
            {#if here.gloss}
              <p class="mt-1 text-[13px] text-slate-500">
                {$lang === 'hu' ? 'szó szerint (angolul):' : 'literally:'} <span class="italic">{here.gloss}</span>
              </p>
            {/if}
            {#if here.translations.length}
              <dl class="mt-2.5 space-y-0.5 text-[13px]">
                {#each here.translations as t}
                  <div class="flex gap-3">
                    <dt class="w-20 shrink-0 text-[11px] leading-5 text-slate-400">{t.label}</dt>
                    <dd class="font-reading text-[15px] leading-5 text-slate-800 dark:text-slate-200">{t.text}</dd>
                  </div>
                {/each}
              </dl>
            {/if}
          </section>
        {/if}

        <!-- how the translations render it everywhere -->
        {#if $selectedWord.renderings && ($selectedWord.renderings.rk2011?.length || $selectedWord.renderings.bsb?.length)}
          <section class="mt-4 border-t border-slate-100 pt-3 dark:border-slate-800">
            <h4 class="text-[11px] uppercase tracking-wide text-slate-400">
              {$lang === 'hu' ? 'Így fordítják a Bibliában' : 'How it is rendered across the Bible'}
            </h4>
            {#each [['rk2011', 'RK2011'], ['bsb', 'BSB']] as [id, label]}
              {#if $selectedWord.renderings[id]?.length}
                <p class="mt-1.5 text-[13px] leading-relaxed text-slate-700 dark:text-slate-300">
                  <span class="mr-1 text-[11px] text-slate-400">{label}</span>
                  {#each $selectedWord.renderings[id] as [word, count], i}
                    <span class="whitespace-nowrap">{word} <span class="text-[11px] tabular-nums text-slate-400">{count}</span></span>{i < $selectedWord.renderings[id].length - 1 ? ' · ' : ''}
                  {/each}
                </p>
              {/if}
            {/each}
          </section>
        {/if}

        <!-- the other Testament: Hebrew words a Greek word stands for in the Septuagint, and back -->
        {#if $selectedWord.equivalents?.length}
          {@const greek = $selectedWord.strong.startsWith('G')}
          {@const hu = $lang === 'hu'}
          <section class="mt-4 border-t border-slate-100 pt-3 dark:border-slate-800">
            <h4 class="text-[11px] uppercase tracking-wide text-slate-400">
              {greek ? (hu ? 'Ószövetségi megfelelők' : 'Old Testament equivalents') : (hu ? 'Újszövetségi megfelelők' : 'New Testament equivalents')}
            </h4>
            <p class="mt-1 text-[11px] text-slate-400">
              {greek
                ? (hu ? 'Ezeket a héber szavakat fordítja ez a görög szó a Septuagintában' : 'Hebrew words this Greek word translates in the Septuagint')
                : (hu ? 'Ezekkel a görög szavakkal fordítja a Septuaginta' : 'Greek words the Septuagint translates it with')}
            </p>
            <div class="mt-2 space-y-1">
              {#each $selectedWord.equivalents as eq (eq.strong)}
                <button type="button" on:click={() => openWord(eq.strong, '')} class="flex w-full items-baseline gap-2 rounded-md px-2 py-1.5 text-left hover:bg-slate-50 dark:hover:bg-slate-800/60">
                  <span class="font-greek text-[17px] text-slate-900 dark:text-slate-50" dir={eq.strong.startsWith('H') ? 'rtl' : 'ltr'}>{eq.lemma}</span>
                  <span class="text-[12px] italic text-slate-500">{eq.translit}</span>
                  <span class="min-w-0 flex-1 truncate text-[13px] text-slate-700 dark:text-slate-300">{(hu && eq.gloss_hu) || eq.gloss_en}</span>
                  {#if eq.uncertain}<span class="text-[11px] text-slate-400" title={hu ? 'bizonytalan párosítás' : 'uncertain match'}>?</span>{/if}
                  <span class="shrink-0 text-[11px] tabular-nums text-slate-400">{eq.occurrences}×</span>
                </button>
              {/each}
            </div>
            <p class="mt-1 text-[11px] text-slate-400">Abbott-Smith · {hu ? 'közkincs' : 'public domain'}{#if $selectedWord.equivalents.some((e) => e.uncertain)}&nbsp;· ? ={hu ? 'bizonytalan párosítás' : 'uncertain match'}{/if}</p>
          </section>
        {/if}

        <!-- how often, where -->
        <details class="group mt-4 border-t border-slate-100 pt-3 dark:border-slate-800">
          <summary class="flex cursor-pointer list-none items-baseline justify-between text-[13px] text-slate-600 dark:text-slate-300">
            <span>
              {$selectedWord.total_occurrences}× · {$selectedWord.total_verses} {$lang === 'hu' ? 'versben' : 'verses'}
            </span>
            <span class="text-[11px] text-slate-400 group-open:hidden">{$lang === 'hu' ? 'könyvenként' : 'by book'}</span>
          </summary>
          <div class="mt-2 space-y-1">
            {#each books as [book, count]}
              <div class="flex items-center gap-2 text-[11px] text-slate-500">
                <span class="w-14 shrink-0" title={bookFull(book, $lang === 'hu')}>{bookShort(book, $lang === 'hu')}</span>
                <div class="h-1 flex-1 rounded-full bg-slate-100 dark:bg-slate-800">
                  <div class="h-full rounded-full bg-amber-600/80" style="width: {((count as number) / maxBookCount) * 100}%"></div>
                </div>
                <span class="w-8 shrink-0 text-right tabular-nums">{count}</span>
              </div>
            {/each}
          </div>
        </details>

        <!-- dictionary entry: English, one numbered point per line -->
        {#if $selectedWord.definition_en}
          <details class="group mt-3 border-t border-slate-100 pt-3 dark:border-slate-800" open={$selectedWord.definition_en.length < 320}>
            <summary class="flex cursor-pointer list-none items-baseline justify-between text-[13px] text-slate-600 dark:text-slate-300">
              <span>{$lang === 'hu' ? ($selectedWord.definition_hu ? 'Szótári szócikk (gépi fordítás)' : 'Szótári szócikk (angol)') : 'Dictionary entry'}</span>
              <span class="text-[11px] text-slate-400">{$selectedWord.strong.startsWith('H') ? 'BDB' : 'Abbott-Smith'}</span>
            </summary>
            <p class="mt-2 whitespace-pre-line text-[12px] leading-relaxed text-slate-600 dark:text-slate-400">{($lang === 'hu' && $selectedWord.definition_hu) || $selectedWord.definition_en}</p>
          </details>
        {/if}

        {#if $selectedWord.descriptions?.length}
          <Descriptions items={$selectedWord.descriptions} />
        {/if}

        <!-- where else -->
        <div class="mt-3 border-t border-slate-100 pt-3 dark:border-slate-800">
          <div class="text-[13px] text-slate-600 dark:text-slate-300">
            {$lang === 'hu' ? 'Hasonló előfordulások' : 'Similar occurrences'}
          </div>
          <p class="mt-1 text-[11px] leading-snug text-slate-400">
            {$lang === 'hu'
              ? `Csak ez az egy szó (${$selectedWord.strong}) számít: azok a versek, ahol előfordul. A sorrendet a vers teljes szókincsének hasonlósága adja a megnyitott verséhez (TF-IDF koszinusz), nem a szó maga.`
              : `Only this one word (${$selectedWord.strong}) counts: the verses where it occurs. Order is the similarity of each verse's whole vocabulary to the verse you opened (TF-IDF cosine), not the word itself.`}
          </p>
          {#if occurrencesError}
            <p class="mt-2 text-[12px] text-rose-600 dark:text-rose-400">{occurrencesError}</p>
          {:else if loadingOccurrences}
            <p class="mt-2 text-[12px] text-slate-400">…</p>
          {:else if occurrences.length === 0}
            <p class="mt-2 text-[12px] text-slate-400">{$lang === 'hu' ? 'Nincs más előfordulás.' : 'No other occurrence.'}</p>
          {:else}
            <ul class="mt-2 space-y-3">
              {#each occurrences as occ}
                <li>
                  <div class="flex items-baseline justify-between gap-2 text-[12px]">
                    <span class="font-semibold text-slate-800 dark:text-slate-200">{occ.ref}</span>
                    <span class="shrink-0 tabular-nums text-slate-400" title={$lang === 'hu' ? 'szókincs-hasonlóság (TF-IDF)' : 'vocabulary similarity (TF-IDF)'}>
                      {#if occ.identical_form}<span class="mr-1 text-emerald-600" title={$lang === 'hu' ? 'azonos alak' : 'identical form'}>=</span>{/if}{((occ.similarity_score ?? 0) * 100).toFixed(0)}%
                    </span>
                  </div>
                  <p class="font-reading mt-0.5 text-[14px] leading-snug text-slate-600 dark:text-slate-400">{occ.text}</p>
                </li>
              {/each}
            </ul>
          {/if}
        </div>
      {/if}
    </div>
  {/key}
{/snippet}

{#snippet headButtons()}
  <!-- one button in the corner: back when there is something to go back to, else close -->
  {#if $panelDepth > 1}
    <button type="button" on:click={panelBack} class="flex h-10 w-10 items-center justify-center rounded-full border border-slate-200 bg-white/90 text-slate-600 shadow-sm backdrop-blur hover:bg-slate-50 hover:text-slate-900 active:bg-slate-100 dark:border-neutral-700 dark:bg-neutral-800/90 dark:text-slate-300 dark:hover:bg-neutral-700 dark:hover:text-slate-100" aria-label={$lang === 'hu' ? 'Vissza' : 'Back'}><ChevronLeft size={22} strokeWidth={2} /></button>
  {:else}
    <button type="button" on:click={closePanel} class="flex h-10 w-10 items-center justify-center rounded-full border border-slate-200 bg-white/90 text-slate-600 shadow-sm backdrop-blur hover:bg-slate-50 hover:text-slate-900 active:bg-slate-100 dark:border-neutral-700 dark:bg-neutral-800/90 dark:text-slate-300 dark:hover:bg-neutral-700 dark:hover:text-slate-100" aria-label={$lang === 'hu' ? 'Bezárás' : 'Close'} title="Esc"><X size={20} strokeWidth={2} /></button>
  {/if}
{/snippet}

{#if $isWordPanelOpen && isDesktop}
  <aside
    style="--pw: {$wordPanelWidth}px"
    class="fixed bottom-0 right-0 top-0 z-40 flex w-[var(--pw)] flex-col border-l border-slate-200 bg-white dark:border-slate-800 dark:bg-neutral-900"
    aria-label={$lang === 'hu' ? 'Szó' : 'Word'}
  >
    <!-- drag the left edge to resize -->
    <div
      role="separator"
      aria-orientation="vertical"
      class="absolute inset-y-0 -left-1 w-2 cursor-col-resize touch-none hover:bg-amber-400/40 {dragging ? 'bg-amber-400/50' : ''}"
      on:pointerdown={startDrag}
      on:pointermove={onDrag}
      on:pointerup={endDrag}
      on:pointercancel={endDrag}
    ></div>
    <div class="flex shrink-0 items-center gap-1 border-b border-slate-100 px-3 py-1 dark:border-slate-800">
      {@render headButtons()}
      <button type="button" on:click={toggleBig} class="ml-auto rounded px-2 py-0.5 text-[12px] text-slate-400 hover:text-slate-900 dark:hover:text-slate-100" title={$lang === 'hu' ? 'Nagyobb / kisebb' : 'Larger / smaller'}>
        {big ? '⤡' : '⤢'}
      </button>
    </div>
    <div class="flex-1 overflow-y-auto overflow-x-hidden px-6 pb-6 pt-4 {dragging ? 'select-none' : ''}" use:swipeable>
      {@render body()}
    </div>
  </aside>
{/if}

{#if !isDesktop}
  <!-- no overlay and no focus trap: the text behind stays tappable, so another word can be picked
       while the sheet is open. Snap: peek (word and meaning) or full height. -->
  <BottomSheet.Root
    bind:isSheetOpen={$isWordPanelOpen}
    snapPoints={[0.42, 1]}
    startingSnapPoint={0.42}
    maxHeight={0.92}
    disableBackgroundInteraction={false}
    disableClickOutside={true}
    disableFocusTrap={true}
    onclose={closePanel}
    sheetAnimation={{ durationInMs: 320, easing: 'cubic-bezier(0.32, 0.72, 0, 1)' }}
  >
    <BottomSheet.Sheet class="rounded-t-2xl border-t border-slate-200 bg-white shadow-[0_-10px_40px_-15px_rgba(15,23,42,0.25)] dark:border-slate-800 dark:bg-neutral-900" aria-label={$lang === 'hu' ? 'Szó' : 'Word'}>
      <BottomSheet.Handle class="flex h-6 items-center justify-center">
        <div class="h-1.5 w-10 rounded-full bg-slate-300 dark:bg-slate-600"></div>
      </BottomSheet.Handle>
      <!-- the corner button floats over the sheet and does not scroll with the text -->
      <div class="absolute left-3 top-3 z-20">{@render headButtons()}</div>
      <BottomSheet.Content class="px-5 pb-[max(2rem,env(safe-area-inset-bottom))]">
        <!-- a thin fade where the text scrolls under the top edge -->
        <div class="pointer-events-none sticky top-0 z-10 -mx-5 -mb-3 h-3 bg-gradient-to-b from-white to-transparent dark:from-neutral-900"></div>
        <div use:swipeable class="-mx-5 overflow-x-clip px-5 pt-9">
          {@render body()}
        </div>
      </BottomSheet.Content>
    </BottomSheet.Sheet>
  </BottomSheet.Root>
{/if}
