<script lang="ts">
  // One quiet line of measured numbers, shown only in the detailed view.
  import type { SearchResponse } from '$lib/types';
  export let response: SearchResponse;
  import { lang } from '$lib/stores';
  $: d = response.debug;
</script>

{#if d}
  <p class="font-mono text-[11px] leading-relaxed text-slate-400">
    {$lang === 'hu' ? response.route_reason : `route: ${response.route}`}<br />
    {response.model} ({d.dimensions}-d)
    · {$lang === 'hu' ? 'beágyazás' : 'embedding'} {d.embed_time_ms} ms{d.embedder ? ` (${d.embedder})` : ''}
    · Qdrant {d.qdrant_time_ms} ms
    · {$lang === 'hu' ? 'adatbázis' : 'database'} {d.d1_time_ms} ms
    {#if d.cpu_time_ms != null}· CPU {d.cpu_time_ms} ms{/if}
    {#if d.retrieval_counts.verse}· top {d.retrieval_counts.verse}/{d.retrieval_counts.window}/{d.retrieval_counts.pericope}{/if}
    {#if d.fusion_weights}· {$lang === 'hu' ? 'súlyok' : 'weights'} {d.fusion_weights.verse}/{d.fusion_weights.window}/{d.fusion_weights.pericope}{/if}
  </p>
{/if}
