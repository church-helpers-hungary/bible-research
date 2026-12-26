<script lang="ts">
  // The whole book: every chapter, one click each.
  import { page } from '$app/state';
  import { afterNavigate } from '$app/navigation';
  import { getBook, type BookResponse } from '$lib/api';
  import { lang } from '$lib/stores';

  let data: BookResponse | null = null;
  let error: string | null = null;
  let book = '';
  let tParam: string | null = null;
  function sync() {
    book = page.params.book ?? '';
    tParam = page.url.searchParams.get('t');
  }
  sync();
  afterNavigate(sync);
  $: t = tParam || ($lang === 'hu' ? 'rk2011' : 'bsb');
  $: hu = $lang === 'hu';
  $: if (book) load(book, t);

  async function load(b: string, tr: string) {
    data = null;
    error = null;
    try {
      data = await getBook(b, tr);
    } catch (e: any) {
      error = e?.message;
    }
  }
</script>

<div class="mx-auto w-full max-w-2xl px-5 pt-4 sm:px-8">
  <a href="/read" class="text-[12px] text-slate-400 hover:text-slate-900 dark:hover:text-slate-100">← {hu ? 'könyvek' : 'books'}</a>
  {#if error}
    <p class="mt-4 text-[14px] text-rose-600">{error}</p>
  {:else if data}
    <h1 class="font-reading mt-2 text-[24px] font-semibold text-slate-900 dark:text-slate-100">{hu ? data.book.name_hu : data.book.name_en}</h1>
    <p class="text-[13px] text-slate-400">{data.chapters} {hu ? 'fejezet' : 'chapters'}</p>
    <div class="mt-5 grid grid-cols-6 gap-2 sm:grid-cols-10">
      {#each data.verse_counts as n, i}
        <a href="/read/{book}/{i + 1}?t={t}" class="rounded border border-slate-200 py-1.5 text-center text-[14px] tabular-nums text-slate-600 transition hover:border-slate-900 hover:text-slate-900 dark:border-slate-800 dark:text-slate-300 dark:hover:border-slate-300" title="{n} {hu ? 'vers' : 'verses'}">{i + 1}</a>
      {/each}
    </div>
  {:else}
    <p class="mt-6 text-slate-300">…</p>
  {/if}
</div>
