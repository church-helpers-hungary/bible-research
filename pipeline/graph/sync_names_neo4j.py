#!/usr/bin/env python3
"""Copy `entities.name_hu` from pipeline/graph/out/graph.sqlite into the running Neo4j graph, without a reload
(a reload with load_neo4j.py would drop the entity vectors). Run after hungarian_names.py or
pipeline/translate-api/fix_names.py changed names. Uses the Neo4j HTTP API with pipeline/graph/.env; no model.

Usage:  python3 pipeline/graph/sync_names_neo4j.py
"""
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import local_api  # noqa: E402  (graph_query and the connection settings)

g = sqlite3.connect(ROOT / "graph/out/graph.sqlite")
want = {i: n for i, n in g.execute("SELECT id, name_hu FROM entities WHERE kind <> 'event'")}
have = {r["id"]: r["name_hu"] for r in local_api.graph_query("MATCH (e:Entity) RETURN e.id AS id, e.name_hu AS name_hu")}
rows = [{"id": i, "name": n} for i, n in want.items() if i in have and (have[i] or None) != (n or None)]
for k in range(0, len(rows), 500):
    local_api.graph_query("UNWIND $rows AS r MATCH (e:Entity {id: r.id}) SET e.name_hu = r.name", rows=rows[k:k + 500])
print(f"{len(rows)} names updated in Neo4j (of {len(have)} nodes)")
for r in rows[:8]:
    print(f"  {r['id'][:40]:<40} {have[r['id']]} -> {r['name']}")
