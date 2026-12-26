#!/usr/bin/env python3
"""Embed people, places, groups and events and load the vectors into Neo4j
(vectorizer steps V1-V2, indexes B and C).

Two vectors per item. `embedding` = the full text below; `embedding_brief` = the one-line
description alone (event: its title). The search uses the mean of the two cosines, scanned
exactly: measured on 50 no-name questions this finds the right item first for 84 % (full text
alone 74 %, one-liner alone 80 %; Neo4j's approximate vector index on the full text only 54 %).

Full text per item:
  person / place / group ... - Hungarian and English name, the short description, family
      (parents, children, group), the summary and the start of the TIPNR article (<= 900 chars)
  event - title, the people and places of it, year, and the RK2011 text of its first verses
      (<= 600 chars), so a Hungarian description of the event has Hungarian words to match

Embedding runs on Cloudflare Workers AI (bge-m3), never on this machine; finished texts are
cached in pipeline/graph/out/entity_cache.npz. The vectors are written to the `embedding` property of the
Entity nodes and a vector index `entity_embedding` (cosine) is created.

NOTE: pipeline/graph/load_neo4j.py wipes and reloads the graph, which removes the vectors. Run this script
again after it (the cache makes that a few seconds, with no new embedding calls).

Usage:  python3 pipeline/graph/embed_entities.py [--no-load]
"""
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import embed_items                                         # noqa: E402  (the Workers AI embedder + cache)
from load_neo4j import Neo4j, read_env                     # noqa: E402

embed_items.CACHE = HERE / "out" / "entity_cache.npz"
INDEX = "entity_embedding"


def clip(text, n):
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0]


def build_texts():
    g = sqlite3.connect(HERE / "out" / "graph.sqlite")
    g.row_factory = sqlite3.Row
    bible = sqlite3.connect(HERE.parent / "v2db/out/bible_v2_plan.sqlite")
    ents = {r["id"]: r for r in g.execute("SELECT * FROM entities")}
    name = lambda i: ents[i]["name_hu"] or ents[i]["name_en"] if i in ents else None
    links = defaultdict(lambda: defaultdict(list))
    for f, rel, t in g.execute("SELECT from_id, rel, to_id FROM entity_links"):
        links[f][rel].append(t)
        links[t]["~" + rel].append(f)
    order = {r[0]: i for i, r in enumerate(bible.execute(
        "SELECT v.osis_id FROM verses v JOIN books b ON b.osis = v.book WHERE v.translation_id='rk2011' "
        "ORDER BY b.ord, v.chapter, v.verse"))}
    ev_verses = defaultdict(list)
    for osis, eid in g.execute("SELECT osis_id, entity_id FROM verse_entities WHERE via='event'"):
        ev_verses[eid].append(osis)
    vtext = lambda o: (bible.execute("SELECT text FROM verses WHERE translation_id='rk2011' AND osis_id=?",
                                     (o,)).fetchone() or [""])[0]
    names = lambda ids, n=8: ", ".join(dict.fromkeys(x for x in (name(i) for i in ids[:n]) if x))

    out = []
    for eid, e in ents.items():
        if e["kind"] == "event":
            l = links[eid]
            parts = [e["name_en"]]
            who = names(l["~took_part_in"])
            where = names(l["happened_at"])
            if who:
                parts.append(f"Résztvevők / people: {who}")
            if where:
                parts.append(f"Hely / place: {where}")
            verses = sorted((o for o in ev_verses[eid] if o in order), key=order.get)[:4]
            passage = clip(" ".join(vtext(o) for o in verses), 600)
            if passage:
                parts.append(passage)
            text = ". ".join(parts)
        else:
            l = links[eid]
            head = " / ".join(dict.fromkeys(x for x in (e["name_hu"], e["name_en"]) if x))
            parts = [head, e["brief"] or ""]
            fam = []
            if l["child_of"]:
                fam.append(f"szülei / parents: {names(l['child_of'])}")
            if l["~child_of"]:
                fam.append(f"gyermekei / children: {names(l['~child_of'])}")
            if l["partner_of"] or l["~partner_of"]:
                fam.append(f"házastársa / spouse: {names(l['partner_of'] + l['~partner_of'])}")
            if l["member_of"]:
                fam.append(f"csoport / group: {names(l['member_of'])}")
            parts.append("; ".join(fam))
            parts.append(clip(e["summary"], 300))
            text = clip(". ".join(p for p in parts if p), 500) + ". " + clip(e["article"], 900)
            text = text.strip(". ") if not e["article"] else text
        short = e["name_en"] if e["kind"] == "event" else (e["brief"] or e["name_en"])
        out.append((eid, text, short))
    return out


def main():
    items = build_texts()
    kinds = defaultdict(int)
    print(f"{len(items)} texts; average {sum(len(t) for _, t, _ in items) // len(items)} characters")
    emb = embed_items.Embedder()
    vecs = emb.embed([t for _, t, _ in items])
    brief = emb.embed([b for _, _, b in items])          # second vector: the one-line description alone
    np.save(HERE / "out" / "entity_vectors.npy", vecs)
    np.save(HERE / "out" / "entity_brief_vectors.npy", brief)
    (HERE / "out" / "entity_vector_ids.txt").write_text("\n".join(i for i, _, _ in items))
    if "--no-load" in sys.argv:
        return
    db = Neo4j(read_env())
    rows = [{"id": it[0], "v": v.tolist(), "b": b.tolist()} for it, v, b in zip(items, vecs, brief)]
    for k in range(0, len(rows), 200):
        db.run("UNWIND $rows AS r MATCH (e:Entity {id: r.id}) SET e.embedding = r.v, e.embedding_brief = r.b",
               rows=rows[k:k + 200])
    db.run(f"CREATE VECTOR INDEX {INDEX} IF NOT EXISTS FOR (e:Entity) ON (e.embedding) "
           "OPTIONS {indexConfig: {`vector.dimensions`: 1024, `vector.similarity_function`: 'cosine'}}")
    db.run(f"CREATE VECTOR INDEX {INDEX}_brief IF NOT EXISTS FOR (e:Entity) ON (e.embedding_brief) "
           "OPTIONS {indexConfig: {`vector.dimensions`: 1024, `vector.similarity_function`: 'cosine'}}")
    db.run(f"CALL db.awaitIndex('{INDEX}', 120)")
    db.run(f"CALL db.awaitIndex('{INDEX}_brief', 120)")
    n = db.run("MATCH (e:Entity) WHERE e.embedding IS NOT NULL RETURN count(e) AS n")[0]["n"]
    print(f"Neo4j: {n:,} of {len(items):,} entities have a vector; index {INDEX} is online")


if __name__ == "__main__":
    main()
