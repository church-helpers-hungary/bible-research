#!/usr/bin/env python3
"""Put the Septuagint word links (pipeline/v2db/out/word_links.csv, made by pipeline/v2db/build_word_links.py) into the
running Neo4j graph, without a reload:

    (:Lemma {strong: "G2478"})-[:LXX_FOR {uncertain}]->(:Lemma {strong: "H1368"})

"The Greek word stands for this Hebrew word in the Greek Old Testament." Missing Lemma nodes are made
with lemma and glosses from the lexicon. Old LXX_FOR links are removed first, so a rerun is exact.
Uses the Neo4j HTTP API with pipeline/graph/.env; no model.

Usage:  python3 pipeline/graph/sync_word_links_neo4j.py
"""
import csv
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import local_api  # noqa: E402  (graph_query and the connection settings)

pairs = list(csv.DictReader(open(ROOT / "v2db/out/word_links.csv")))
lex = sqlite3.connect(ROOT / "v2db/out/bible_v2_d1_mirror.sqlite")
info = {s: (l, ge, gh) for s, l, ge, gh in lex.execute("SELECT strong, lemma, gloss_en, gloss_hu FROM lexicon")}
words = sorted({p["greek"] for p in pairs} | {p["hebrew"] for p in pairs})
nodes = [{"strong": s, "lemma": info[s][0], "gloss_en": info[s][1], "gloss_hu": info[s][2]} for s in words]
rows = [{"g": p["greek"], "h": p["hebrew"], "u": p["uncertain"] == "1"} for p in pairs]

local_api.graph_query("MATCH ()-[r:LXX_FOR]->() DELETE r")
for k in range(0, len(nodes), 1000):
    local_api.graph_query(
        "UNWIND $rows AS r MERGE (w:Lemma {strong: r.strong}) "
        "ON CREATE SET w.lemma = r.lemma, w.gloss_en = r.gloss_en, w.gloss_hu = r.gloss_hu",
        rows=nodes[k:k + 1000])
for k in range(0, len(rows), 1000):
    local_api.graph_query(
        "UNWIND $rows AS r MATCH (g:Lemma {strong: r.g}), (h:Lemma {strong: r.h}) "
        "CREATE (g)-[:LXX_FOR {uncertain: r.u}]->(h)", rows=rows[k:k + 1000])
n = local_api.graph_query("MATCH ()-[r:LXX_FOR]->() RETURN count(r) AS n")[0]["n"]
print(f"{n} LXX_FOR links in Neo4j ({len(rows)} pairs, {len(nodes)} words)")
