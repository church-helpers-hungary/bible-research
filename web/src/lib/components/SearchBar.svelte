<script lang="ts">
  // The search line. Nothing else is on screen until there is something to read.
  import { lang, depth, fusionWeights, searchLoading } from '$lib/stores';
  import { createEventDispatcher, onMount } from 'svelte';

  export let query = '';
  export let showExamples = false;
  const dispatch = createEventDispatcher();

  // Example questions, grouped by what the search does with them. `q` is what is searched,
  // `label` (optional) what is shown.
  type Ex = { q: string; label?: string };
  const ex = (...qs: (string | Ex)[]): Ex[] => qs.map((q) => (typeof q === 'string' ? { q } : q));
  const examples: Record<'hu' | 'en', { title: string; items: Ex[] }[]> = {
    hu: [
      {
        title: 'Kérdések, témák',
        items: ex('Mi a szeretet lényege?', 'Ne aggódjatok a holnap miatt', 'Hogyan bocsássak meg?', 'Mi a hit?',
          'Hogyan imádkozzunk?', 'Reménység a szenvedésben', 'Isten gondoskodik a szegényekről', 'Félelem helyett bátorság',
          'Az alázat fontossága', 'Jézus hegyi beszéde', 'A tékozló fiú', 'Isten országa olyan, mint…')
      },
      {
        // each of these also returned related sermons when added (2026-11-17, bar 0.65)
        title: 'Kérdések prédikációkkal',
        items: ex('Miért engedi meg Isten a szenvedést?', 'Mi a hit általi megigazulás?', 'Jézus feltámadásának jelentősége',
          'A Szentlélek vezetése', 'Hogyan lehet bizonyosságom az üdvösségről?', 'Megtérés és bűnbánat',
          'Hogyan imádkozzak, ha nem kapok választ?', 'Mi az egyház feladata a világban?', 'Mi van a halál után?',
          'Hogyan győzhetem le a kísértést?')
      },
      {
        title: 'Személyek, helyek',
        items: ex('Jakab', 'Mózes', 'Ruth', 'Bétel', 'Pál és Barnabás', 'Jakab és János', 'Mi történt Bételben?', 'Péter eseményei')
      },
      {
        title: 'Családi kapcsolatok',
        items: ex('Dávid fiai', 'Ki volt Salamon anyja?', 'Dávid feleségei', 'Mózes testvérei', 'Jákób lányai',
          'Ruth és Dávid kapcsolata', 'Ábrahám és Mózes kapcsolata', 'Jézus ősei', 'Ábrahám leszármazottai')
      },
      {
        title: 'Igehelyek',
        items: ex('Ján 3,16-18', 'Zsolt 23', '1Kor 13', 'Mt 5,1-12', 'Róm 8,28', 'Ézs 53', '1Móz 1')
      },
      {
        title: 'Eredeti szavak (Strong-szám)',
        items: ex({ q: 'G26', label: 'G26 agapé – szeretet' }, { q: 'G4102', label: 'G4102 pisztisz – hit' },
          { q: 'G5485', label: 'G5485 kharisz – kegyelem' }, { q: 'H2617', label: 'H2617 heszed – hűség' },
          { q: 'H7965', label: 'H7965 sálóm – béke' })
      }
    ],
    en: [
      {
        title: 'Questions, topics',
        items: ex('Love is patient and kind', 'Do not worry about tomorrow', 'How do I forgive?', 'What is faith?',
          'How should we pray?', 'Hope in suffering', 'God cares for the poor', 'Courage instead of fear',
          'Humility', 'Sermon on the Mount', 'The prodigal son', 'The kingdom of God is like…')
      },
      {
        title: 'Questions with sermons',
        items: ex('Why does God allow suffering?', 'Justification by faith', 'How can I be sure of my salvation?',
          'Christian perfection', 'The meaning of the resurrection', 'How to overcome temptation')
      },
      {
        title: 'People, places',
        items: ex('James', 'Moses', 'Ruth', 'Bethel', 'Paul and Barnabas', 'James and John', 'Jesus and Peter')
      },
      {
        title: 'Family',
        items: ex('sons of Jacob', 'mother of Solomon', "David's wives", "Moses' siblings", 'Ruth and David relationship',
          'ancestors of Jesus', 'descendants of Abraham')
      },
      {
        title: 'References',
        items: ex('John 3:16-18', 'Ps 23', '1 Cor 13', 'Matt 5:1-12', 'Rom 8:28', 'Isa 53', 'Gen 1')
      },
      {
        title: 'Original words (Strong’s)',
        items: ex({ q: 'G26', label: 'G26 agapē – love' }, { q: 'G4102', label: 'G4102 pistis – faith' },
          { q: 'G5485', label: 'G5485 charis – grace' }, { q: 'H2617', label: 'H2617 hesed – loyal love' },
          { q: 'H7965', label: 'H7965 shalom – peace' })
      }
    ]
  };

  function clear() {
    query = '';
    dispatch('clear');
    input?.focus();
  }
  let input: HTMLTextAreaElement;

  // A long question wraps onto more lines instead of scrolling out of sight: the field is a text
  // area as tall as its text. Enter still searches; a pasted line break becomes a space.
  function fit() {
    if (!input) return;
    input.style.height = 'auto';
    input.style.height = `${input.scrollHeight}px`;
  }
  function onInput() {
    if (input && /[\r\n]/.test(input.value)) {
      const at = input.selectionStart;
      input.value = input.value.replace(/[\r\n]+/g, ' ');
      query = input.value;
      input.setSelectionRange(at, at);
    }
    fit();
  }
  // the text also changes from outside (an example, Clear, Back): fit after it is drawn
  $: query, typeof window !== 'undefined' && requestAnimationFrame(fit);
  onMount(() => {
    fit();
    const ro = new ResizeObserver(() => fit());
    if (input) ro.observe(input);
    return () => ro.disconnect();
  });

  // Enter / the phone keyboard's OK-Search key always searches. The text is read from the field
  // itself (on iPhone the bound value can lag behind the last keystroke), and the keyboard closes.
  function submit() {
    const q = (input?.value ?? query).trim();
    if (!q) return;
    query = q;
    input?.blur();
    dispatch('search', { query: q });
  }
  function onKeydown(e: KeyboardEvent) {
    if (e.key === 'Enter' && !e.isComposing) {
      e.preventDefault();
      submit();
    }
  }
  // an example: search for it directly (the field itself still shows the old text at this moment)
  function pick(q: string) {
    query = q;
    input?.blur();
    dispatch('search', { query: q });
  }
</script>

<div class="w-full">
  <form action="/" role="search" on:submit|preventDefault={submit} class="flex items-start gap-3 border-b border-slate-300 pb-2 transition focus-within:border-slate-900 dark:border-slate-700 dark:focus-within:border-slate-200">
    <!-- svelte-ignore a11y-autofocus -->
    <textarea
      rows="1"
      bind:this={input}
      bind:value={query}
      on:keydown={onKeydown}
      on:input={onInput}
      enterkeyhint="search"
      autocomplete="off"
      autofocus
      placeholder={$lang === 'hu' ? 'Kérdés, téma, igehely (Ján 3,16) vagy Strong-szám…' : 'A question, a topic, a reference (John 3:16) or a Strong’s number…'}
      class="font-reading block w-full resize-none overflow-hidden bg-transparent text-[22px] leading-snug text-slate-900 placeholder:text-slate-300 focus:outline-none dark:text-slate-100 dark:placeholder:text-slate-600"
    ></textarea>
    {#if query}
      <button type="button" on:click={clear} class="mt-2 shrink-0 text-[18px] leading-none text-slate-300 transition hover:text-slate-900 dark:hover:text-slate-100" aria-label={$lang === 'hu' ? 'Törlés' : 'Clear'} title={$lang === 'hu' ? 'Keresés és találatok törlése' : 'Clear search and results'}>×</button>
    {/if}
    <button type="submit" class="mt-2 shrink-0 text-[13px] text-slate-400 transition hover:text-slate-900 dark:hover:text-slate-100 {$searchLoading || !query.trim() ? 'opacity-40' : ''}">
      {$searchLoading ? '…' : $lang === 'hu' ? 'keres' : 'search'}
    </button>
  </form>

  {#if showExamples}
    <div class="mt-6 space-y-4">
      {#each examples[$lang] as group}
        <div>
          <div class="text-[11px] font-medium uppercase tracking-wide text-slate-400 dark:text-slate-500">{group.title}</div>
          <div class="mt-1 flex flex-wrap gap-x-5 gap-y-1.5 text-[14px] text-slate-500 dark:text-slate-400">
            {#each group.items as item}
              <button type="button" on:click={() => pick(item.q)} class="text-left transition hover:text-slate-900 dark:hover:text-slate-100">{item.label ?? item.q}</button>
            {/each}
          </div>
        </div>
      {/each}
    </div>
  {/if}

  {#if $depth === 'technical'}
    <div class="mt-4 grid grid-cols-3 gap-4 text-[11px] text-slate-400">
      {#each [['verse', $lang === 'hu' ? 'vers' : 'verse'], ['window', $lang === 'hu' ? 'ablak' : 'window'], ['pericope', $lang === 'hu' ? 'szakasz' : 'section']] as [key, label]}
        <label class="block">
          <span class="flex justify-between font-mono"><span>{label}</span><span>{$fusionWeights[key].toFixed(2)}</span></span>
          <input type="range" min="0" max="1" step="0.05" bind:value={$fusionWeights[key]} class="mt-1 w-full accent-slate-700" />
        </label>
      {/each}
    </div>
  {/if}
</div>
