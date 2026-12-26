<script lang="ts">
  // Bible reader: the list of books.
  import { BOOKS } from '$lib/api';
  import { lang } from '$lib/stores';
  $: hu = $lang === 'hu';
  const groups = [
    ['OT', 'Ószövetség', 'Old Testament'],
    ['NT', 'Újszövetség', 'New Testament']
  ];
</script>

<div class="mx-auto w-full max-w-2xl px-5 pt-4 sm:px-8">
  <h1 class="font-reading text-[22px] font-semibold text-slate-900 dark:text-slate-100">{hu ? 'Biblia' : 'Bible'}</h1>
  {#each groups as [id, nameHu, nameEn]}
    <h2 class="mt-6 text-[11px] uppercase tracking-wide text-slate-400">{hu ? nameHu : nameEn}</h2>
    <div class="mt-2 flex flex-wrap gap-x-5 gap-y-2 text-[15px]">
      {#each BOOKS.filter((b) => b.testament === id) as b}
        <a href="/read/{b.osis}" class="text-slate-600 transition hover:text-slate-900 dark:text-slate-300 dark:hover:text-white">{hu ? b.name_hu : b.name_en}</a>
      {/each}
    </div>
  {/each}
</div>
