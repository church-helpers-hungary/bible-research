#!/usr/bin/env python3
"""Load the graph tables into Neo4j (graph phase, step 2).

Reads pipeline/graph/out/graph.sqlite (built by build_graph_tables.py) and the Bible database,
wipes the target Neo4j database and loads it again from scratch. Talks to Neo4j only
through the HTTP Query API (POST /db/<db>/query/v2), the same call a Cloudflare Worker
can make, so the script works unchanged against the local Docker container and AuraDB.

Connection settings come from the environment or pipeline/graph/.env:
  NEO4J_URL (default http://localhost:7474), NEO4J_USER, NEO4J_PASSWORD, NEO4J_DB (neo4j)

Usage:
  python3 pipeline/graph/load_neo4j.py                 # full rebuild, cross-references with votes >= 3
  python3 pipeline/graph/load_neo4j.py --min-votes 5   # fewer cross-references (AuraDB Free budget)
  python3 pipeline/graph/load_neo4j.py --check         # only print counts

Graph model
  (:Book {osis, ord, testament, name_hu, name_en})
  (:Verse {osis, book, chapter, verse})-[:IN_SECTION]->(:Section {id, title_en, title_hu})
  (:Section)-[:IN_BOOK]->(:Book)
  (:Verse)-[:XREF {votes, to_end}]->(:Verse)
  (:Verse)-[:MENTIONS {strong, via}]->(:Entity)   via: name | group (the verse names the
                                                    people, e.g. "Jews" under Judah) | event
  (:Entity:Person|Place|Group|Event|Being|Other {id, name_en, name_hu, ...})
  (:Entity)-[:CHILD_OF|DESCENDANT_OF|SIBLING_OF|PARTNER_OF|MEMBER_OF|FOUNDED_BY|
             TOOK_PART_IN|HAPPENED_AT|PART_OF {uncertain, source}]->(:Entity)
  (:Entity)-[:NAMED_BY]->(:Lemma {strong, lemma, gloss_en, gloss_hu})
"""
import argparse
import base64
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GRAPH_DB = ROOT / "out" / "graph.sqlite"
BIBLE_DB = ROOT.parent / "v2db" / "out" / "bible_v2_plan.sqlite"
AURA_FREE = {"nodes": 200_000, "relationships": 400_000}
BATCH = 5_000
LABEL = {"person": "Person", "place": "Place", "group": "Group", "event": "Event",
         "being": "Being", "other": "Other"}


def read_env():
    env = dict(os.environ)
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() and key.strip() not in env:
                env[key.strip()] = value.strip()
    return env


class Neo4j:
    def __init__(self, env):
        self.url = f"{env.get('NEO4J_URL', 'http://localhost:7474').rstrip('/')}" \
                   f"/db/{env.get('NEO4J_DB', 'neo4j')}/query/v2"
        token = f"{env.get('NEO4J_USER', 'neo4j')}:{env['NEO4J_PASSWORD']}"
        self.auth = "Basic " + base64.b64encode(token.encode()).decode()

    def run(self, statement, **params):
        body = json.dumps({"statement": statement, "parameters": params}).encode()
        for attempt in range(4):
            req = urllib.request.Request(self.url, data=body, method="POST", headers={
                "Content-Type": "application/json", "Accept": "application/json",
                "Authorization": self.auth})
            try:
                with urllib.request.urlopen(req, timeout=300) as resp:
                    data = json.load(resp)
                break
            except urllib.error.HTTPError as err:
                detail = err.read().decode(errors="replace")
                if err.code < 500 or attempt == 3:
                    raise SystemExit(f"Neo4j error {err.code}: {detail[:500]}\n{statement[:200]}")
            except urllib.error.URLError as err:
                if attempt == 3:
                    raise SystemExit(f"Neo4j not reachable at {self.url}: {err.reason}")
            time.sleep(2 * (attempt + 1))
        if data.get("errors"):
            raise SystemExit(f"Neo4j error: {data['errors']}\n{statement[:200]}")
        fields, values = data["data"]["fields"], data["data"]["values"]
        return [dict(zip(fields, row)) for row in values]

    def batched(self, statement, rows, label):
        start = time.time()
        for i in range(0, len(rows), BATCH):
            self.run(statement, rows=rows[i:i + BATCH])
        print(f"  {label:<28} {len(rows):>8,}  {time.time() - start:5.1f} s")


def verse_order(bible):
    """Every verse id we hold, in canonical order (book ord, chapter, verse)."""
    return [r[0] for r in bible.execute("""
        SELECT v.osis_id FROM (SELECT DISTINCT osis_id, book, chapter, verse FROM verses) v
        JOIN books b ON b.osis = v.book ORDER BY b.ord, v.chapter, v.verse""")]


def sections(bible, order):
    """BSB section headings (the finest division we hold) with the RK2011 title that starts
    at the same verse, and the verse -> section assignment."""
    index = {osis: i for i, osis in enumerate(order)}
    hu = {s: t for s, t in bible.execute(
        "SELECT osis_start, title FROM headings WHERE translation_id='rk2011'")}
    heads = sorted((index[s], s, e, t) for s, e, t in bible.execute(
        "SELECT osis_start, osis_end, title FROM headings WHERE translation_id='bsb'") if s in index)
    nodes, members = [], []
    for n, (i, start, end, title) in enumerate(heads):
        # a section runs to the verse before the next heading, never past its book
        stop = heads[n + 1][0] if n + 1 < len(heads) else len(order)
        book = start.split(".")[0]
        sid = f"{start}-{end}"
        nodes.append({"id": sid, "start": start, "end": end, "book": book,
                      "title_en": title, "title_hu": hu.get(start)})
        for osis in order[i:stop]:
            if osis.split(".")[0] != book:
                break
            members.append({"v": osis, "s": sid})
    return nodes, members


def load(neo, min_votes):
    bible = sqlite3.connect(BIBLE_DB)
    graph = sqlite3.connect(GRAPH_DB)

    print("wiping the database")
    neo.run("MATCH (n) CALL (n) { DETACH DELETE n } IN TRANSACTIONS OF 10000 ROWS")
    for label, key in (("Book", "osis"), ("Verse", "osis"), ("Section", "id"),
                       ("Entity", "id"), ("Lemma", "strong")):
        neo.run(f"CREATE CONSTRAINT {label.lower()}_{key} IF NOT EXISTS "
                f"FOR (n:{label}) REQUIRE n.{key} IS UNIQUE")
    neo.run("CREATE INDEX entity_name IF NOT EXISTS FOR (n:Entity) ON (n.name_en)")
    neo.run("CREATE INDEX xref_votes IF NOT EXISTS FOR ()-[r:XREF]-() ON (r.votes)")
    neo.run("CALL db.awaitIndexes(300)")

    print("nodes")
    books = [dict(zip(("osis", "ord", "testament", "name_hu", "name_en"), r))
             for r in bible.execute("SELECT osis, ord, testament, name_hu, name_en FROM books")]
    neo.batched("UNWIND $rows AS r CREATE (b:Book) SET b = r", books, "Book")

    order = verse_order(bible)
    verses = [{"osis": o, "book": o.split(".")[0], "chapter": int(o.split(".")[1]),
               "verse": int(o.split(".")[2])} for o in order]
    neo.batched("UNWIND $rows AS r CREATE (v:Verse) SET v = r", verses, "Verse")

    sec_nodes, sec_members = sections(bible, order)
    neo.batched("UNWIND $rows AS r CREATE (s:Section) SET s = r", sec_nodes, "Section")

    used = {r[0] for r in graph.execute("SELECT DISTINCT strong FROM entity_names WHERE strong<>''")}
    lemmas = [dict(zip(("strong", "lemma", "gloss_en", "gloss_hu"), r)) for r in bible.execute(
        "SELECT strong, lemma, gloss_en, gloss_hu FROM lexicon") if r[0] in used]
    neo.batched("UNWIND $rows AS r CREATE (l:Lemma) SET l = r", lemmas, "Lemma (names only)")

    cols = ("id", "kind", "name_en", "name_hu", "gender", "strong", "brief", "summary",
            "lat", "lon", "first_osis", "start_year", "verse_count", "source")
    entities = [{k: v for k, v in zip(cols, r) if v is not None}
                for r in graph.execute(f"SELECT {', '.join(cols)} FROM entities")]
    for kind, label in LABEL.items():
        rows = [e for e in entities if e["kind"] == kind]
        neo.batched(f"UNWIND $rows AS r CREATE (e:Entity:{label}) SET e = r", rows, f"Entity:{label}")

    # TIPNR adds unnamed generations it infers from genealogies (e.g. 9 between Matthan and
    # Jacob, counted from Luke 3); they are real nodes but have no name in the text
    neo.run("MATCH (e:Person) WHERE e.name_en STARTS WITH 'Unnamed' SET e.inferred = true")

    print("relationships")
    neo.batched("""UNWIND $rows AS r MATCH (v:Verse {osis: r.v}), (s:Section {id: r.s})
                   CREATE (v)-[:IN_SECTION]->(s)""", sec_members, "IN_SECTION")
    neo.batched("""UNWIND $rows AS r MATCH (s:Section {id: r.id}), (b:Book {osis: r.book})
                   CREATE (s)-[:IN_BOOK]->(b)""", sec_nodes, "IN_BOOK")

    xrefs = [{"a": a, "b": b, "end": e, "votes": n} for a, b, e, n in graph.execute(
        "SELECT from_osis, to_osis, to_end_osis, votes FROM cross_refs WHERE votes >= ?", (min_votes,))]
    neo.batched("""UNWIND $rows AS r MATCH (a:Verse {osis: r.a}), (b:Verse {osis: r.b})
                   CREATE (a)-[x:XREF {votes: r.votes}]->(b) SET x.to_end = r.end""",
                xrefs, f"XREF (votes >= {min_votes})")

    mentions = [{"v": v, "e": e, "s": s, "via": via} for v, e, s, via in graph.execute(
        """SELECT osis_id, entity_id, group_concat(NULLIF(strong, ''), ','),
                  CASE WHEN SUM(via = 'name') > 0 THEN 'name' ELSE MAX(via) END
           FROM verse_entities GROUP BY osis_id, entity_id""")]
    neo.batched("""UNWIND $rows AS r MATCH (v:Verse {osis: r.v}), (e:Entity {id: r.e})
                   CREATE (v)-[m:MENTIONS {via: r.via}]->(e) SET m.strong = r.s""",
                mentions, "MENTIONS")

    for (rel,) in graph.execute("SELECT DISTINCT rel FROM entity_links ORDER BY rel"):
        rows = [{"a": a, "b": b, "u": bool(u), "src": s} for a, b, u, s in graph.execute(
            "SELECT from_id, to_id, uncertain, source FROM entity_links WHERE rel=?", (rel,))]
        neo.batched(f"""UNWIND $rows AS r MATCH (a:Entity {{id: r.a}}), (b:Entity {{id: r.b}})
                        CREATE (a)-[:{rel.upper()} {{uncertain: r.u, source: r.src}}]->(b)""",
                    rows, rel.upper())

    named = [{"e": e, "s": s} for e, s in graph.execute(
        "SELECT DISTINCT entity_id, strong FROM entity_names WHERE strong<>''")]
    neo.batched("""UNWIND $rows AS r MATCH (e:Entity {id: r.e}), (l:Lemma {strong: r.s})
                   CREATE (e)-[:NAMED_BY]->(l)""", named, "NAMED_BY")


def check(neo):
    nodes = neo.run("MATCH (n) RETURN count(n) AS n")[0]["n"]
    rels = neo.run("MATCH ()-[r]->() RETURN count(r) AS n")[0]["n"]
    print("\ncounts")
    for row in neo.run("MATCH (n) UNWIND labels(n) AS l RETURN l, count(*) AS n ORDER BY n DESC"):
        print(f"  :{row['l']:<27} {row['n']:>8,}")
    for row in neo.run("MATCH ()-[r]->() RETURN type(r) AS t, count(*) AS n ORDER BY n DESC"):
        print(f"  [{row['t']}]{'':<{26 - len(row['t'])}} {row['n']:>8,}")
    print(f"\n  nodes          {nodes:>8,}  of AuraDB Free {AURA_FREE['nodes']:,} "
          f"({nodes / AURA_FREE['nodes']:.0%})")
    print(f"  relationships  {rels:>8,}  of AuraDB Free {AURA_FREE['relationships']:,} "
          f"({rels / AURA_FREE['relationships']:.0%})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-votes", type=int, default=3)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    env = read_env()
    if "NEO4J_PASSWORD" not in env:
        sys.exit("NEO4J_PASSWORD is not set (environment or pipeline/graph/.env)")
    neo = Neo4j(env)
    if not args.check:
        start = time.time()
        load(neo, args.min_votes)
        print(f"loaded in {time.time() - start:.0f} s")
    check(neo)


if __name__ == "__main__":
    main()
