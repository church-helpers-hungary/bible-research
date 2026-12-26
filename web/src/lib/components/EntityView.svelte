<script lang="ts">
  import { bookShort } from '$lib/bookAbbr';
  // A person, place, group or event from the knowledge graph, in the word panel. Every name in it
  // opens that entity; the original-language name opens the word study.
  import { selectedEntity, selectedEntityOsis, selectedEntityTranslation, lang } from '$lib/stores';
  import Descriptions from './Descriptions.svelte';
  import { openEntity, openWord } from '$lib/wordActions';
  import type { EntityRef, EntityEvent } from '$lib/types';
  import { getEntity } from '$lib/api';

  $: translation = $selectedEntityTranslation;

  let error: string | null = null;
  $: e = $selectedEntity!;
  $: hu = $lang === 'hu';
  // the summary in the reader's language goes right under the name; the other sources stay below
  $: lead = hu ? ['wikipedia_hu', 'passage'] : ['wikipedia_en'];
  $: here = $selectedEntityOsis;

  // The verses the item appears in: neighbouring verses of one chapter are shown as one passage
  // ("1Mózes 18:20–25") with small verse numbers, as in the search results; "more" loads the next ones.
  type V = { osis: string; ref: string; text: string; is_here: boolean };
  let extra: V[] = [];
  let extraFor = '';
  let loadingMore = false;
  let noMore = false; // the API sent nothing new (an API without paging): hide the button
  $: if (e && extraFor !== e.id) {
    extraFor = e.id;
    extra = [];
    noMore = false;
  }
  $: allVerses = [...(e?.verses ?? []), ...extra];
  const chapterOf = (osis: string) => osis.split('.').slice(0, 2).join('.');
  const verseNo = (osis: string) => Number(osis.split('.')[2]);
  // verses come with the reader's verse first, then in Bible order; a passage is a run of verses
  // that follow each other in one chapter
  $: passages = allVerses.reduce((acc: { verses: V[]; here: boolean }[], v) => {
    const last = acc[acc.length - 1];
    const prev = last?.verses[last.verses.length - 1];
    if (prev && chapterOf(prev.osis) === chapterOf(v.osis) && verseNo(v.osis) === verseNo(prev.osis) + 1) {
      last.verses.push(v);
      last.here ||= v.is_here;
    } else acc.push({ verses: [v], here: v.is_here });
    return acc;
  }, []);
  const passageRef = (vs: V[]) => (vs.length === 1 ? vs[0].ref : `${vs[0].ref}–${verseNo(vs[vs.length - 1].osis)}`);
  async function moreVerses() {
    loadingMore = true;
    const id = e.id;
    try {
      const next = await getEntity(id, translation, here, allVerses.length, 30);
      if (extraFor !== id) return;
      const have = new Set(allVerses.map((v) => v.osis));
      const fresh = next.verses.filter((v) => !have.has(v.osis));
      if (fresh.length) extra = [...extra, ...fresh];
      else noMore = true;
    } catch (err: any) {
      error = err?.message || (hu ? 'A további versek nem tölthetők be.' : 'More verses could not be loaded.');
    } finally {
      loadingMore = false;
    }
  }

  const KIND_HU: Record<string, string> = {
    person: 'személy', place: 'hely', group: 'csoport', event: 'esemény', being: 'természetfeletti lény', other: 'egyéb név'
  };
  const KIND_EN: Record<string, string> = {
    person: 'person', place: 'place', group: 'group', event: 'event', being: 'supernatural being', other: 'other name'
  };
  $: kindLabel = (hu ? KIND_HU : KIND_EN)[e.kind] + (e.gender === 'Male' ? (hu ? ' · férfi' : ' · man') : e.gender === 'Female' ? (hu ? ' · nő' : ' · woman') : '');
  $: title = (hu && e.name_hu) || e.name_en;

  // "Matt.14.3" -> "Mt 14,3": tells apart relatives with the same name ("Fülöp, Fülöp")
  const refText = (o: string) => { const [b, c, v] = o.split('.'); return `${bookShort(b, hu)} ${c}${hu ? ',' : ':'}${v}`; };
  const nameOf = (r: EntityRef) => (r.inferred ? (hu ? 'névtelen' : 'unnamed') : (hu && r.name_hu) || r.name_en);
  const year = (y?: number | null) => (y == null ? '' : y < 0 ? (hu ? `Kr. e. ${-y}` : `${-y} BC`) : hu ? `Kr. u. ${y}` : `AD ${y}`);

  async function go(id: string) {
    error = await openEntity(id, null, translation);
  }
  async function word(strong: string) {
    error = await openWord(strong, here || e.verses[0]?.osis || '', null);
  }

  $: family = [
    { label: hu ? 'Szülők' : 'Parents', items: e.parents },
    { label: hu ? 'Házastárs' : 'Spouse', items: e.partners },
    { label: hu ? 'Testvérek' : 'Siblings', items: e.siblings },
    { label: hu ? 'Gyermekek' : 'Children', items: e.children },
    { label: hu ? 'Ős' : 'Ancestor', items: e.ancestors },
    { label: hu ? 'Törzs, nép' : 'Tribe, people', items: e.groups },
    { label: hu ? 'Alapította' : 'Founded by', items: e.founders },
    { label: hu ? 'Alapított' : 'Founded', items: e.founded },
    { label: hu ? 'Résztvevők' : 'Participants', items: e.participants },
    { label: hu ? 'Helyszín' : 'Place', items: e.places }
  ].filter((f) => f.items?.length);

  $: eventLists = [
    { label: hu ? 'Események' : 'Events', items: e.events },
    { label: hu ? 'Itt történt' : 'Happened here', items: e.events_here },
    { label: hu ? 'Része ennek' : 'Part of', items: e.part_of },
    { label: hu ? 'Részei' : 'Parts', items: e.parts }
  ].filter((f) => f.items?.length);

  const readHref = (osis: string) => {
    const [b, c, v] = osis.split('.');
    return `/read/${b}/${c}?t=${translation}&v=${v}`;
  };
  const sub = 'text-[11px] uppercase tracking-wide text-slate-400';
  const chip = 'text-left text-slate-800 underline decoration-dotted decoration-slate-300 underline-offset-4 hover:text-amber-700 dark:text-slate-200 dark:decoration-slate-600 dark:hover:text-amber-400';
</script>

<div>
  <div class="text-[11px] uppercase tracking-wide text-slate-400">{kindLabel}</div>
  <div class="font-reading mt-0.5 text-[28px] leading-tight text-slate-900 dark:text-slate-50">{title}</div>
  {#if hu && e.name_hu && e.name_hu !== e.name_en}
    <div class="mt-0.5 text-[13px] text-slate-500">{e.name_en}</div>
  {/if}

  <!-- someone the Bible does not name ("father of Elizabeth": English name in lower case) has no word
       of their own; the word in the verse is the other person's name -->
  {#if e.words.length && !/^[a-z]/.test(e.name_en)}
    <p class="mt-2 flex flex-wrap gap-x-3 text-[13px]">
      {#each e.words as w}
        <button type="button" on:click={() => word(w.strong)} class="font-greek {chip}" title={hu ? 'A szó adatai' : 'Word study'}>
          {w.lemma} <span class="font-mono text-[10px] text-slate-400">{w.strong}</span>
        </button>
      {/each}
    </p>
  {/if}

  {#if e.brief}
    <p class="mt-3 text-[14px] leading-snug text-slate-700 dark:text-slate-300">
      {#if hu && e.brief_hu}{e.brief_hu}{:else}{e.brief}{#if hu}<span class="ml-1 text-[11px] text-slate-400">(angol)</span>{/if}{/if}
    </p>
  {/if}

  {#if e.descriptions?.length}
    <Descriptions items={e.descriptions} only={lead} />
  {/if}

  {#if e.lat != null && e.lon != null}
    <p class="mt-2 text-[12px] text-slate-500">
      <a
        class="hover:text-slate-900 dark:hover:text-slate-100"
        href="https://www.openstreetmap.org/?mlat={e.lat}&mlon={e.lon}#map=10/{e.lat}/{e.lon}"
        target="_blank"
        rel="noopener noreferrer">{hu ? 'térképen' : 'on a map'} ↗</a
      >
      <span class="ml-1 tabular-nums text-slate-400">{e.lat.toFixed(3)}, {e.lon.toFixed(3)}</span>
    </p>
  {/if}

  {#if e.kind === 'event' && e.start_year != null}
    <p class="mt-2 text-[13px] text-slate-500">{year(e.start_year)} <span class="text-[11px] text-slate-400">({hu ? 'hagyományos kronológia' : 'traditional chronology'})</span></p>
  {/if}

  {#if family.length}
    <section class="mt-5 border-t border-slate-100 pt-3 dark:border-slate-800">
      <dl class="space-y-1.5 text-[14px]">
        {#each family as f}
          <div class="flex gap-3">
            <dt class="w-24 shrink-0 pt-px text-[12px] text-slate-400">{f.label}</dt>
            <dd class="leading-6">{#each f.items as r, i}<button type="button" on:click={() => go(r.id)} class="{chip} {r.inferred ? 'italic text-slate-400' : ''}">{nameOf(r)}{r.uncertain ? '?' : ''}</button>{#if r.ref}{' '}<span class="text-[12px] text-slate-400">({refText(r.ref)})</span>{/if}{#if r.nonbiblical}{' '}<span class="text-[11px] text-slate-400" title={hu ? 'Josephus írja, a Biblia nem' : 'From Josephus, not the Bible'}>(nem bibliai)</span>{/if}{i < f.items.length - 1 ? ', ' : ''}{/each}</dd>
          </div>
        {/each}
      </dl>
    </section>
  {/if}

  {#if e.kind === 'group' && e.member_count}
    <section class="mt-5 border-t border-slate-100 pt-3 dark:border-slate-800">
      <h4 class={sub}>{hu ? 'Tagjai' : 'Members'} · {e.member_count}</h4>
      <p class="mt-1.5 text-[14px] leading-6">{#each e.members as r, i}<button type="button" on:click={() => go(r.id)} class={chip}>{nameOf(r)}</button>{i < e.members.length - 1 ? ', ' : ''}{/each}{#if e.member_count > e.members.length}<span class="text-slate-400"> …</span>{/if}</p>
    </section>
  {/if}

  {#each eventLists as list}
    <section class="mt-5 border-t border-slate-100 pt-3 dark:border-slate-800">
      <h4 class={sub}>{list.label}</h4>
      <ul class="mt-1.5 space-y-1 text-[14px]">
        {#each list.items as ev}
          <li class="flex gap-3">
            <span class="w-20 shrink-0 text-[12px] tabular-nums text-slate-400">{year(ev.start_year)}</span>
            <span>
              <button type="button" on:click={() => go(ev.id)} class={chip}>{(hu && ev.name_hu) || ev.name_en}</button>
              {#if ev.places?.length}
                <span class="text-slate-400">·</span>
                {#each ev.places as p, i}<button type="button" on:click={() => go(p.id)} class="text-slate-500 hover:text-amber-700 dark:hover:text-amber-400">{nameOf(p)}</button>{i < ev.places.length - 1 ? ', ' : ''}{/each}
              {/if}
            </span>
          </li>
        {/each}
      </ul>
    </section>
  {/each}

  {#if e.descriptions?.length}
    <Descriptions items={e.descriptions} except={lead} />
  {:else if e.article}
    <details class="group mt-4 border-t border-slate-100 pt-3 dark:border-slate-800">
      <summary class="flex cursor-pointer list-none items-baseline justify-between text-[13px] text-slate-600 dark:text-slate-300">
        <span>{hu ? 'Leírás (angol)' : 'Description'}</span>
      </summary>
      <p class="mt-2 text-[13px] leading-relaxed text-slate-600 dark:text-slate-400">{e.article}</p>
    </details>
  {/if}

  <!-- groups such as "Júda törzse" are named in no verse of their own: no "0 versben" -->
  {#if e.verse_count > 0}
  <section class="mt-4 border-t border-slate-100 pt-3 dark:border-slate-800">
    <h4 class={sub}>{e.verse_count} {hu ? 'versben' : 'verses'}</h4>
    <ul class="mt-2 space-y-3">
      {#each passages as p}
        <li>
          <a href={readHref(p.verses[0].osis)} class="text-[12px] font-semibold hover:text-amber-700 dark:hover:text-amber-400 {p.here ? 'text-amber-700 dark:text-amber-400' : 'text-slate-800 dark:text-slate-200'}">{passageRef(p.verses)}</a>
          <p class="font-reading mt-0.5 text-[14px] leading-snug text-slate-600 dark:text-slate-400">
            {#each p.verses as v, i}{#if p.verses.length > 1}<sup class="mr-0.5 font-sans text-[9px] text-slate-400 {i ? 'ml-1' : ''}">{verseNo(v.osis)}</sup>{/if}{v.text}{' '}{/each}
          </p>
        </li>
      {/each}
    </ul>
    {#if allVerses.length < e.verse_count && !noMore}
      <button type="button" on:click={moreVerses} disabled={loadingMore} class="mt-3 text-[13px] text-slate-500 underline decoration-dotted underline-offset-4 hover:text-amber-700 dark:text-slate-400 dark:hover:text-amber-400">
        {loadingMore ? '…' : hu ? `+ további versek (még ${e.verse_count - allVerses.length})` : `+ more verses (${e.verse_count - allVerses.length} left)`}
      </button>
    {/if}
  </section>
  {/if}

  {#if error}<p class="mt-2 text-[12px] text-rose-600 dark:text-rose-400">{error}</p>{/if}
  <p class="mt-4 text-[11px] text-slate-400">{hu ? 'Forrás' : 'Source'}: {e.source_note}</p>
</div>
