<script lang="ts">
  // An exact answer from the knowledge graph, above the search results: "Dávid fiai", "Pál és
  // Barnabás" (the verses naming both), "Ruth és Dávid kapcsolata" (the family chain). Every name
  // opens the person or place in the side panel; every reference opens the chapter.
  import { tick } from 'svelte';
  import type { GraphAnswer, GraphPerson } from '$lib/types';
  import { lang, selectedEntity } from '$lib/stores';
  import { openEntity } from '$lib/wordActions';

  export let answer: GraphAnswer;
  export let translation = 'rk2011';

  let error: string | null = null;
  let allVerses = false;
  let allGens = false;
  const FIRST_GENS = 4;          // generations shown before "show all"
  $: hu = $lang === 'hu';

  const nameOf = (p: GraphPerson) =>
    hu && p.name_hu ? p.name_hu : p.inferred || p.name_en?.startsWith('Unnamed') ? (hu ? 'névtelen' : 'unnamed') : p.name_en || p.name_hu || '';
  const vague = (p: GraphPerson) => (p.inferred || p.described ? 'italic text-slate-400' : '');
  const year = (y?: number | null) => (y == null ? '' : y < 0 ? (hu ? `Kr. e. ${-y}` : `${-y} BC`) : hu ? `Kr. u. ${y}` : `AD ${y}`);
  const ROLE: Record<string, [string, string]> = {
    son: ['fia', 'son'], daughter: ['lánya', 'daughter'], father: ['apja', 'father'], mother: ['anyja', 'mother'],
    husband: ['férje', 'husband'], wife: ['felesége', 'wife'], brother: ['testvére', 'brother'], sister: ['testvére', 'sister']
  };
  const readHref = (osis: string) => {
    const [b, c, v] = osis.split('.');
    return `/read/${b}/${c}?t=${translation}&v=${v}`;
  };
  async function open(id: string) {
    error = await openEntity(id, null, translation);
  }

  // after "kevesebb" the list shrinks under the reader: bring the box's top back into view
  let box: HTMLElement;
  async function collapsed() {
    await tick();
    if (box && box.getBoundingClientRect().top < 0) box.scrollIntoView({ block: 'start', behavior: 'smooth' });
  }
  function toggleVerses() {
    allVerses = !allVerses;
    if (!allVerses) collapsed();
  }
  function toggleGens() {
    allGens = !allGens;
    if (!allGens) collapsed();
  }

  // ancestors / descendants come with their generation: one row per generation
  $: generations =
    answer.type === 'relation' && (answer.rel === 'ancestors' || answer.rel === 'descendants')
      ? Object.entries(
          answer.items.reduce<Record<number, GraphPerson[]>>((acc, p) => {
            (acc[p.generation ?? 0] ??= []).push(p);
            return acc;
          }, {})
        )
      : [];

  $: shownGens = allGens ? generations : generations.slice(0, FIRST_GENS);

  // ancestors with parent links (`of`): a family tree. Every row is one person with their mother on
  // the same row ("Jójákin · anyja: Nehustá"); the father is the next row. So the father's line is
  // one straight column, without indent. A mother whose own parents are known has a folded branch
  // ("▸ ősei"), one step in: herself, then her father's line. A parent the source marks with "?" (a
  // tradition, not the Bible: Naamah as Shem's mother) is shown with "?" and "bizonytalan", and the
  // line follows a sure parent where there is one. A branch that reaches the father's line
  // (Luke's line through Mary meets Matthew's at David) stops there: "lásd a fő ágon".
  // People the Bible does not name but whose place the source infers (STEPBible: 9 generations
  // between Matthan and Jacob, from the count in Luke 3) are kept: a run of them is one row,
  // "9 névtelen nemzedék", with the source's reason; the next named person is the child's "őse".
  type TreeRow = {
    p: GraphPerson; level: number; gen: number; role: string; child: string; again: boolean;
    run?: GraphPerson[]; mother?: GraphPerson; branch?: number; hidden: string[]; subject?: boolean; toMain?: boolean;
    unsure?: boolean; motherUnsure?: boolean; nonbib?: boolean; motherNonbib?: boolean;
  };
  const unnamed = (p: GraphPerson) => !!p.inferred || !!p.name_en?.startsWith('Unnamed');
  // the clause of the source's summary that says why the person is assumed
  const why = (p: GraphPerson) => {
    const t = (hu && p.summary_hu) || p.summary || '';
    return t.split(';').map((x) => x.trim()).find((x) => /következtet|inferred/.test(x)) ?? '';
  };
  let openBranches: string[] = [];
  const toggleBranch = (id: string) =>
    (openBranches = openBranches.includes(id) ? openBranches.filter((x) => x !== id) : [...openBranches, id]);
  $: tree = (() => {
    if (answer.type !== 'relation' || answer.rel !== 'ancestors' || !answer.items.some((p) => p.of)) return [];
    const parents = new Map<string, GraphPerson[]>();
    for (const p of answer.items)
      for (const c of p.of ?? []) {
        if (!parents.has(c)) parents.set(c, []);
        parents.get(c)!.push(p);
      }
    const female = (p: GraphPerson) => p.gender === 'Female';
    // parent of `child` only by a link the source marks with "?" (Naamah as Noah's wife: tradition)
    const unsure = (parent: GraphPerson, child: string) => !!parent.of_uncertain?.includes(child);
    // parent of `child` by a link from Josephus, not the Bible (Aristobulus, father of Herodias)
    const nonbib = (parent: GraphPerson, child: string) => !!parent.of_nonbiblical?.includes(child);
    // the line follows a sure father first, then any sure parent
    const headOf = (ps: GraphPerson[], child = '') =>
      ps.find((p) => !female(p) && !unsure(p, child)) ?? ps.find((p) => !unsure(p, child)) ?? ps.find((p) => !female(p)) ?? ps[0];
    // the subject's father line: a branch that reaches it points back instead of repeating it
    const main = new Set<string>();
    for (let id = answer.subject.id; ; ) {
      const f = headOf(parents.get(id) ?? [], id);
      if (!f || main.has(f.id)) break;
      main.add(f.id);
      id = f.id;
    }
    const rows: TreeRow[] = [];
    const seen = new Set<string>([answer.subject.id]);
    // the parents of `of` (shown in row `at`): the mother on that row, the father as the next row
    const line = (at: TreeRow, level: number, hidden: string[], skipped = false) => {
      const ps = parents.get(at.p.id) ?? [];
      const head = headOf(ps, at.p.id);
      const mother = ps.find((p) => p !== head && female(p) && !unsure(p, at.p.id)) ?? ps.find((p) => p !== head && female(p));
      const childName = nameOf(at.p);
      if (mother) {
        at.mother = mother;
        at.motherUnsure = unsure(mother, at.p.id);
        at.motherNonbib = nonbib(mother, at.p.id);
        if (!seen.has(mother.id) && (parents.get(mother.id) ?? []).length) {
          seen.add(mother.id);
          const m: TreeRow = { p: mother, level: level + 1, gen: at.gen + 1, role: hu ? 'anyja' : 'mother', child: childName, again: false, hidden: [...hidden, mother.id] };
          const before = rows.length;
          rows.push(m);
          line(m, level + 1, m.hidden);
          at.branch = rows.length - before;
        } else seen.add(mother.id);
      }
      if (!head || head === mother) return;
      // a branch that reaches the main line stops there with a pointer; the main line keeps its people
      const toMain = hidden.length > 0 && main.has(head.id);
      const again = toMain || seen.has(head.id);
      if (!toMain) seen.add(head.id);
      if (!again && unnamed(head)) {
        // follow the line up while it stays unnamed with one parent
        const run = [head];
        let top = head;
        for (;;) {
          const up = parents.get(top.id) ?? [];
          if (up.length !== 1 || !unnamed(up[0]) || seen.has(up[0].id)) break;
          top = up[0];
          seen.add(top.id);
          run.push(top);
        }
        const r: TreeRow = { p: head, level, gen: at.gen + 1, role: hu ? 'ősei' : 'ancestors', child: childName, again: false, run, hidden };
        rows.push(r);
        // the line goes on above the run; its next person is the child's ancestor, not father
        const next = parents.get(top.id) ?? [];
        const h2 = headOf(next, top.id);
        if (h2) {
          const again2 = seen.has(h2.id);
          seen.add(h2.id);
          const r2: TreeRow = { p: h2, level, gen: at.gen + run.length + 1, role: hu ? 'őse' : 'ancestor', child: childName, again: again2, hidden };
          rows.push(r2);
          if (!again2) line(r2, level, hidden);
        }
        return;
      }
      const role = skipped ? (hu ? 'őse' : 'ancestor') : female(head) ? (hu ? 'anyja' : 'mother') : hu ? 'apja' : 'father';
      const r: TreeRow = { p: head, level, gen: at.gen + 1, role, child: childName, again, hidden, toMain, unsure: unsure(head, at.p.id), nonbib: nonbib(head, at.p.id) };
      rows.push(r);
      if (!again) line(r, level, hidden);
    };
    const top: TreeRow = { p: answer.subject, level: 0, gen: 0, role: '', child: '', again: false, hidden: [], subject: true };
    rows.push(top);
    line(top, 0, []);
    return rows;
  })();
  $: shownTree = tree.filter((r) => (allGens || r.gen <= FIRST_GENS) && r.hidden.every((id) => openBranches.includes(id)));
  $: treeGens = tree.reduce((m, r) => Math.max(m, r.gen), 0);

  const name = 'underline decoration-dotted decoration-cyan-700/50 underline-offset-4 hover:text-amber-700 dark:hover:text-amber-400';
  $: on = (id: string) => ($selectedEntity?.id === id ? 'font-semibold text-slate-900 dark:text-slate-100' : '');
</script>

<section bind:this={box} class="scroll-mt-4 rounded-md bg-slate-50 px-4 py-3 text-[14px] leading-relaxed text-slate-700 dark:bg-slate-800/40 dark:text-slate-300">
  {#if answer.type === 'relation'}
    <h3 class="font-reading text-[17px] text-slate-900 dark:text-slate-100">
      <button type="button" on:click={() => open(answer.subject.id)} class="font-semibold {name}">{nameOf(answer.subject)}</button>
      {answer.title ? answer.title[hu ? 0 : 1] : answer.rel}
      {#if answer.items.length}<span class="ml-1 font-sans text-[12px] tabular-nums text-slate-400">{answer.items.length}</span>{/if}
    </h3>
    {#if answer.subject.brief}<p class="text-[12px] text-slate-400">{(hu && answer.subject.brief_hu) || answer.subject.brief}</p>{/if}

    {#if !answer.items.length}
      <p class="mt-1 text-slate-500">{hu ? 'Erről nincs adat a gráfban.' : 'The graph has nothing on this.'}</p>
    {:else if tree.length}
      <!-- the family tree: the subject on top, the parents under each person -->
      <div class="mt-2 text-[14px]">
        {#each shownTree as r}
          <div class="flex items-baseline" style="padding-left: {Math.min(r.level, 6) * 14}px">
            {#if !r.subject}<span class="mr-2 shrink-0 self-stretch border-l border-slate-300 dark:border-slate-600" aria-hidden="true"></span>{/if}
            <span class="min-w-0 py-[1px]">
              {#if r.subject}
                <span class="font-semibold text-slate-900 dark:text-slate-100">{nameOf(r.p)}</span>
                {#if r.mother}
                  <span class="text-[12px] text-slate-400"> · {hu ? 'anyja' : 'mother'}:</span>
                  <button type="button" on:click={() => r.mother && open(r.mother.id)} class="{name} {on(r.mother.id)} {vague(r.mother)} text-[13px]">{nameOf(r.mother)}{r.motherUnsure ? '?' : ''}</button>{#if r.motherNonbib}{' '}<span class="text-[12px] text-slate-400">{hu ? '(nem bibliai)' : '(not in the Bible)'}</span>{/if}{#if r.motherUnsure}{' '}<span class="text-[12px] text-slate-400" title={hu ? 'A forrás kérdőjellel jelöli: a Biblia nem mondja ki' : 'Marked with "?" in the source: the Bible does not say so'}> {hu ? '(bizonytalan)' : '(uncertain)'}</span>{/if}
                  {#if r.branch}
                    <button type="button" on:click={() => r.mother && toggleBranch(r.mother.id)} class="ml-1 text-[12px] text-slate-400 underline decoration-dotted underline-offset-4 hover:text-amber-700 dark:hover:text-amber-400">{openBranches.includes(r.mother.id) ? '▾' : '▸'} {hu ? 'ősei' : 'ancestors'} ({r.branch - 1})</button>
                  {/if}
                {/if}
              {:else if r.run}
                <button type="button" on:click={() => open(r.p.id)} class="{name} {on(r.p.id)} italic text-slate-400">{r.run.length} {hu ? 'névtelen nemzedék' : (r.run.length > 1 ? 'unnamed generations' : 'unnamed generation')}</button>
                <span class="text-[12px] text-slate-400"> · {r.child} {r.role}</span>
                <span class="block text-[12px] leading-snug text-slate-400">{hu ? 'A Biblia nem nevezi meg őket' : 'The Bible does not name them'}{why(r.p) ? ` – ${why(r.p)}` : ''}</span>
              {:else}
                <button type="button" on:click={() => open(r.p.id)} class="{name} {on(r.p.id)} {vague(r.p)}" title={(hu && r.p.brief_hu) || r.p.brief || ''}>{nameOf(r.p)}{r.unsure ? '?' : ''}</button>
                <span class="text-[12px] text-slate-400"> · {r.child} {r.role}{r.unsure ? (hu ? ' (bizonytalan)' : ' (uncertain)') : ''}{r.nonbib ? (hu ? ' (nem bibliai)' : ' (not in the Bible)') : ''}{r.toMain ? (hu ? ' · lásd a fő ágon' : ' · see the main line') : r.again ? (hu ? ' · lásd fent' : ' · see above') : ''}</span>
                {#if r.mother}
                  <span class="text-[12px] text-slate-400"> · {hu ? 'anyja' : 'mother'}:</span>
                  <button type="button" on:click={() => r.mother && open(r.mother.id)} class="{name} {on(r.mother.id)} {vague(r.mother)} text-[13px]">{nameOf(r.mother)}{r.motherUnsure ? '?' : ''}</button>{#if r.motherNonbib}{' '}<span class="text-[12px] text-slate-400">{hu ? '(nem bibliai)' : '(not in the Bible)'}</span>{/if}{#if r.motherUnsure}{' '}<span class="text-[12px] text-slate-400" title={hu ? 'A forrás kérdőjellel jelöli: a Biblia nem mondja ki' : 'Marked with "?" in the source: the Bible does not say so'}> {hu ? '(bizonytalan)' : '(uncertain)'}</span>{/if}
                  {#if r.branch}
                    <button type="button" on:click={() => r.mother && toggleBranch(r.mother.id)} class="ml-1 text-[12px] text-slate-400 underline decoration-dotted underline-offset-4 hover:text-amber-700 dark:hover:text-amber-400">{openBranches.includes(r.mother.id) ? '▾' : '▸'} {hu ? 'ősei' : 'ancestors'} ({r.branch - 1})</button>
                  {/if}
                {/if}
              {/if}
            </span>
          </div>
        {/each}
      </div>
      <p class="mt-1 text-[11px] text-slate-400">
        {hu ? 'családfa' : 'family tree'}
        {#if treeGens > FIRST_GENS}
          · {#if allGens}{hu ? `${treeGens} nemzedék` : `${treeGens} generations`}{:else}{hu ? `${treeGens} nemzedékből az első ${FIRST_GENS}` : `first ${FIRST_GENS} of ${treeGens} generations`}{/if}
          · <button type="button" on:click={toggleGens} class="underline decoration-dotted underline-offset-4 hover:text-amber-700 dark:hover:text-amber-400">{allGens ? (hu ? 'kevesebb' : 'show fewer') : hu ? `mutasd mind: ${answer.items.length} személy` : `show all ${answer.items.length} people`}</button>
        {/if}
      </p>
    {:else if generations.length}
      <dl class="mt-2 space-y-1">
        {#each shownGens as [gen, people]}
          <div class="flex gap-3">
            <dt class="w-8 shrink-0 text-right text-[12px] tabular-nums text-slate-400">{gen}.</dt>
            <dd>{#each people as p, i}<button type="button" on:click={() => open(p.id)} class="{name} {on(p.id)} {p.inferred ? 'italic text-slate-400' : ''}">{nameOf(p)}</button>{i < people.length - 1 ? ', ' : ''}{/each}</dd>
          </div>
        {/each}
      </dl>
      <p class="mt-1 text-[11px] text-slate-400">
        {hu ? 'nemzedékenként' : 'by generation'}
        {#if generations.length > FIRST_GENS}
          · {#if allGens}{hu ? `mind: ${generations.length} nemzedék` : `all ${generations.length} generations`}{:else}{hu ? `${generations.length} nemzedékből az első ${FIRST_GENS}` : `first ${FIRST_GENS} of ${generations.length} generations`}{/if}
          · <button type="button" on:click={toggleGens} class="underline decoration-dotted underline-offset-4 hover:text-amber-700 dark:hover:text-amber-400">{allGens ? (hu ? 'kevesebb' : 'show fewer') : hu ? `mutasd mind: ${answer.items.length} személy` : `show all ${answer.items.length} people`}</button>
        {/if}
      </p>
    {:else if answer.rel === 'events'}
      <ul class="mt-2 space-y-1">
        {#each answer.items as ev}
          <li class="flex gap-3">
            <span class="w-20 shrink-0 text-[12px] tabular-nums text-slate-400">{year(ev.start_year)}</span>
            <span>
              <button type="button" on:click={() => open(ev.id)} class="{name} {on(ev.id)}">{(hu && ev.name_hu) || ev.name_en}</button>
              {#if ev.places?.length}<span class="text-slate-400"> · {ev.places.map((p) => (hu && p.name_hu) || p.name_en).join(', ')}</span>{/if}
            </span>
          </li>
        {/each}
      </ul>
    {:else}
      <p class="mt-1.5">{#each answer.items as p, i}<button type="button" on:click={() => open(p.id)} class="{name} {on(p.id)} {p.inferred ? 'italic text-slate-400' : ''}" title={(hu && p.brief_hu) || p.brief || ''}>{nameOf(p)}{p.uncertain ? '?' : ''}</button>{#if p.nonbiblical}{' '}<span class="text-[11px] text-slate-400" title={hu ? 'Josephus írja, a Biblia nem' : 'From Josephus, not the Bible'}>(nem bibliai)</span>{/if}{i < answer.items.length - 1 ? ', ' : ''}{/each}</p>
    {/if}
  {:else}
    <h3 class="font-reading text-[17px] text-slate-900 dark:text-slate-100">
      <button type="button" on:click={() => open(answer.a.id)} class="font-semibold {name}">{nameOf(answer.a)}</button>
      {hu ? 'és' : 'and'}
      <button type="button" on:click={() => open(answer.b.id)} class="font-semibold {name}">{nameOf(answer.b)}</button>
    </h3>

    {#if answer.path}
      <p class="mt-1.5">
        <span class="mr-1 text-[12px] text-slate-400">{hu ? 'Rokonság:' : 'Family:'}</span>
        {#each answer.path as step, i}{#if i}<span class="mx-1 text-slate-300">→</span>{/if}<button type="button" on:click={() => open(step.entity.id)} class="{name} {on(step.entity.id)} {step.entity.inferred ? 'italic text-slate-400' : ''}">{nameOf(step.entity)}</button>{#if step.as}<span class="ml-0.5 text-[12px] text-slate-400">({ROLE[step.as]?.[hu ? 0 : 1] ?? step.as})</span>{/if}{/each}
      </p>
    {/if}

    {#if answer.verse_count}
      <p class="mt-2 text-[12px] text-slate-500">{hu ? `Együtt említi ${answer.verse_count} vers:` : `Named together in ${answer.verse_count} verses:`}</p>
      <ul class="mt-1 space-y-2">
        {#each allVerses ? answer.verses : answer.verses.slice(0, 4) as v}
          <li>
            <a href={readHref(v.osis)} class="text-[12px] font-semibold text-slate-800 hover:text-amber-700 dark:text-slate-200">{v.ref}</a>
            <span class="font-reading ml-1 text-[15px] text-slate-600 dark:text-slate-400">{v.text}</span>
          </li>
        {/each}
      </ul>
      {#if answer.verses.length > 4 || answer.verse_count > answer.verses.length}
        <button type="button" on:click={toggleVerses} class="mt-1 text-[12px] text-slate-400 hover:text-slate-800 dark:hover:text-slate-200">
          {allVerses
            ? hu ? 'kevesebb' : 'fewer'
            : hu ? `mind (${Math.min(answer.verses.length, answer.verse_count)}${answer.verse_count > answer.verses.length ? ` / ${answer.verse_count}` : ''})` : `all (${answer.verses.length})`}
        </button>
      {/if}
    {:else if !answer.path}
      <p class="mt-1 text-slate-500">{hu ? 'Nincs olyan vers, amely mindkettőt név szerint említi.' : 'No verse names both.'}</p>
    {/if}
  {/if}
  {#if error}<p class="mt-1 text-[12px] text-rose-600 dark:text-rose-400">{error}</p>{/if}
  <p class="mt-2 text-[10px] uppercase tracking-wide text-slate-400">{hu ? 'a tudásgráfból · STEPBible, Theographic' : 'from the knowledge graph · STEPBible, Theographic'}</p>
</section>
