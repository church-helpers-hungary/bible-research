# 8. Hybrid search

"Vette a kenyeret" (he took the bread) used to return the anointing at Bethany. To bge-m3, *kenyeret* (bread) and *kenet* (ointment) look alike, and the Last Supper was not among the first 1,000 matches. A
reranker cannot fix what was never found. The search needed the words themselves.

```mermaid
flowchart LR
  Q[query] --> E[bge-m3 vector]
  Q --> K[keywords, SQLite FTS5]
  E --> V[verse 0.5]
  E --> W[window 0.25]
  E --> P[section 0.25]
  E --> T[title 0.25]
  K --> PH[exact phrase 2.0]
  K --> KW[word prefixes 0.5]
  V & W & P & T & PH & KW --> F["weighted RRF<br/>score = Σ weight / (60 + rank)"]
  F --> R[passages]
```

**Rank fusion** uses only positions, so scores on different scales never have to be compared.

**Hungarian endings** are handled by cutting words to a prefix: *kenyeret* becomes `kenyer*`, which also finds *kenyér* once accents are folded. It is simple and has known misses such as *ló* / *lovat*.

| Setting (words / phrase) | Recall@10 | PrimaryHit@5 | Exact quotes in the first 5 |
|---|---|---|---|
| 0 / 0, vectors only | 0.542 | 0.869 | 28 % |
| **0.5 / 2, default** | **0.587** | **0.904** | **98 %** |
| 1 / 3 | 0.554 | 0.894 | 100 % |

Round 3 had rejected BM25, because at full weight it pushed good matches out. At low weight, next to a separate phrase list, it helps. The quote test uses the same phrase matching it measures, so 98 % is an upper bound.

Every detail, including how to repeat the grid: [hybrid_search.md](../hybrid_search.md).

Next: [serving](09-serving.md)
