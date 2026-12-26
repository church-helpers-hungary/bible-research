#!/usr/bin/env python3
"""Wikipedia summaries (Hungarian and English) for places and people (PLAN_descriptions.md, steps D3 / D4).

How an item gets its Wikidata id - never by name alone:
  places  Theographic place -> its OpenBible id (`openBibleUri`) -> the Wikidata id that the OpenBible
          geocoding data gives for that ancient place (pipeline/graph/src/openbible_geo/ancient.jsonl,
          `linked_data` source s7cc8b2).
  people  the Wikidata list of biblical people (pipeline/graph/src/wikimedia/wikidata_bible_people.json, made by
          the SPARQL query in WIKIDATA_QUERY). A Wikidata item is matched to our person when a name
          agrees AND
            - two or more relatives agree (father / mother / child / spouse / sibling), or
            - one relative agrees and the two descriptions agree (cosine of our description and
              the English Wikipedia summary, bge-m3 on Workers AI, >= SIM_WITH_RELATIVE), or
            - no relative is known but the descriptions agree clearly (>= SIM_ALONE) and better
              than for any other person of that name.
          Parents or spouses that disagree lower the score (tradition often names other relatives
          than the text does).

Then the opening section of the Hungarian and of the English Wikipedia page is fetched (MediaWiki
API, plain text, 20 titles per request) and written to `descriptions` in pipeline/graph/out/graph.sqlite with
source `wikipedia_hu` / `wikipedia_en`, the page address and the licence (CC BY-SA 4.0).
All answers are cached in pipeline/graph/src/wikimedia/, so a second run does not use the network.
Run after import_descriptions.py. No model.

Usage:  python3 pipeline/graph/import_wikipedia.py [--report]
"""
import json
import re
import sqlite3
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "src"
WM = SRC / "wikimedia"
UA = {"User-Agent": "BibleGraphDescriptions/0.1 (https://beta.nyiregyhazimetodista.hu)"}
OPENBIBLE_WIKIDATA = "s7cc8b2"
MIN_CHARS = 120
SIM_WITH_RELATIVE = 0.68      # cosine of our description and the Wikipedia summary, when one relative agrees
SIM_ALONE = 0.75              # ... when no relative is known on one side
SIM_MARGIN = 0.05             # ... and the lead over the next person of the same name


def get_json(url, params):
    req = urllib.request.Request(url + "?" + urllib.parse.urlencode(params), headers=UA)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except Exception as err:                    # 429 / 5xx / network: wait and retry
            last = err
            time.sleep(3 * (attempt + 1))
    sys.exit(f"Wikimedia request failed: {last}")


def cache(name):
    p = WM / name
    return json.loads(p.read_text()) if p.exists() else {}


def save(name, data):
    (WM / name).write_text(json.dumps(data, ensure_ascii=False, indent=0))


def key(name):
    """Name for comparing: lower case, no accents, no bracket part, no 'Saint' / 'the Apostle'."""
    s = unicodedata.normalize("NFD", (name or "").lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = re.sub(r"\(.*?\)", "", s)
    s = re.sub(r"^(saint|st\.?|prophet|king|queen) ", "", s.strip())
    s = re.sub(r" (the apostle|the evangelist|the prophet|apostle)$", "", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def sitelinks(qids):
    """Wikidata id -> {'hu': title, 'en': title} (cached)."""
    got = cache("sitelinks.json")
    todo = [q for q in qids if q not in got]
    for i in range(0, len(todo), 50):
        body = get_json("https://www.wikidata.org/w/api.php", {
            "action": "wbgetentities", "ids": "|".join(todo[i:i + 50]), "props": "sitelinks",
            "sitefilter": "huwiki|enwiki", "format": "json"})
        for q, ent in body.get("entities", {}).items():
            sl = ent.get("sitelinks", {})
            got[q] = {lang: sl[f"{lang}wiki"]["title"] for lang in ("hu", "en") if f"{lang}wiki" in sl}
        for q in todo[i:i + 50]:
            got.setdefault(q, {})
        time.sleep(0.2)
    if todo:
        save("sitelinks.json", got)
    return got


def extracts(lang, titles):
    """Page title -> opening section as plain text ('' for a disambiguation or missing page), cached."""
    got = cache(f"extracts_{lang}.json")
    todo = [t for t in dict.fromkeys(titles) if t not in got]
    for i in range(0, len(todo), 20):
        batch = todo[i:i + 20]
        body = get_json(f"https://{lang}.wikipedia.org/w/api.php", {
            "action": "query", "prop": "extracts|pageprops", "exintro": 1, "explaintext": 1, "exlimit": 20,
            "ppprop": "disambiguation", "redirects": 1, "titles": "|".join(batch), "format": "json"})
        q = body.get("query", {})
        final = {t: t for t in batch}
        for step in ("normalized", "redirects"):
            for m in q.get(step, []):
                for t in batch:
                    if final[t] == m["from"]:
                        final[t] = m["to"]
        pages = {p.get("title"): p for p in q.get("pages", {}).values()}
        for t in batch:
            p = pages.get(final[t], {})
            dis = "disambiguation" in p.get("pageprops", {})
            got[t] = "" if dis else (p.get("extract") or "").strip()
        time.sleep(0.2)
    if todo:
        save(f"extracts_{lang}.json", got)
    return got


def place_ids(g):
    """entity id -> Wikidata id, through Theographic's OpenBible link."""
    ours = {tid: eid for eid, tid in g.execute("SELECT entity_id, name_en FROM entity_names WHERE form='theographic_id'")}
    wd = {}
    for line in open(SRC / "openbible_geo" / "ancient.jsonl"):
        a = json.loads(line)
        q = (a.get("linked_data") or {}).get(OPENBIBLE_WIKIDATA, {}).get("id")
        if q:
            wd[a["id"]] = q
    out = {}
    for rec in json.load(open(SRC / "theographic" / "places.json")):
        eid = ours.get(rec["id"])
        uri = rec["fields"].get("openBibleUri") or ""
        q = wd.get(uri.rsplit("/", 1)[-1])
        if eid and q:
            out[eid] = q
    return out


def people_ids(g, sim):
    """entity id -> (Wikidata id, how). `sim(item, entity)` = cosine of the two descriptions, or None
    when the Wikidata item has no English Wikipedia summary."""
    people = json.load(open(WM / "wikidata_bible_people.json"))
    names = defaultdict(set)                         # entity -> name keys
    kinds = {i: k for i, k in g.execute("SELECT id, kind FROM entities")}
    for eid, n in g.execute("SELECT entity_id, name_en FROM entity_names WHERE form <> 'theographic_id'"):
        if kinds.get(eid) in ("person", "being") and key(n):
            names[eid].add(key(n))
    for eid, n in g.execute("SELECT id, name_en FROM entities WHERE kind IN ('person','being')"):
        names[eid].add(key(n))
    by_name = defaultdict(set)
    for eid, ks in names.items():
        for k in ks:
            by_name[k].add(eid)
    rel = {r: defaultdict(set) for r in ("parent", "child", "spouse", "sibling")}
    for a, r, b in g.execute("SELECT from_id, rel, to_id FROM entity_links WHERE rel IN ('child_of','partner_of','sibling_of')"):
        if r == "child_of":
            rel["parent"][a] |= names.get(b, set()); rel["child"][b] |= names.get(a, set())
        elif r == "partner_of":
            rel["spouse"][a] |= names.get(b, set()); rel["spouse"][b] |= names.get(a, set())
        else:
            rel["sibling"][a] |= names.get(b, set()); rel["sibling"][b] |= names.get(a, set())
    book_en = {}
    b = sqlite3.connect(HERE.parent / "v2db/out/bible_v2_plan.sqlite")
    for osis, name in b.execute("SELECT osis, name_en FROM books"):
        base = re.sub(r"^\d+ ", "", name)
        book_en[osis] = base
    books_of = defaultdict(set)
    for osis, eid in g.execute("SELECT osis_id, entity_id FROM verse_entities"):
        books_of[eid].add(osis.split(".")[0])

    verses = {i: n or 0 for i, n in g.execute("SELECT id, verse_count FROM entities")}

    def first(k):                                    # "judas iscariot" -> "judas", "herod the great" -> "herod"
        return k.split(" ")[0] if " " in k else None

    def keys_of(text, short=False):
        ks = {key(x) for x in (text or "").split("|") if key(x)}
        return ks | ({first(k) for k in ks if first(k)} if short else set())

    def book_cue(eid, text):
        out = []
        for bk in books_of[eid]:
            name = book_en.get(bk)
            if not name:
                continue
            if re.search(rf"\b(Book|Books|Gospel|Epistle|Letter)s? (of|to|to the|according to) {re.escape(name)}\b|"
                         rf"\b{re.escape(name)} \d+", text) or \
                    name in ("Genesis", "Exodus", "Leviticus", "Numbers", "Deuteronomy", "Acts", "Revelation",
                             "Judges", "Psalms", "Chronicles", "Kings") and re.search(rf"\b{re.escape(name)}\b", text):
                out.append(name)
        return out

    label_count = defaultdict(int)
    for p in people:
        p["label_key"] = key(p["label"])
        p["keys"] = keys_of(p["label"] + "|" + (p.get("alts") or ""))
        label_count[p["label_key"]] += 1
    found, claims = {}, defaultdict(list)            # item -> [(score, entity, how)]
    calib = []
    for p in people:
        wd_rel = {"parent": keys_of(p.get("father", "") + "|" + p.get("mother", ""), True),
                  "child": keys_of(p.get("child", ""), True), "spouse": keys_of(p.get("spouse", ""), True),
                  "sibling": keys_of(p.get("sibling", ""), True)}
        short = {first(p["label_key"])} - {None}
        if re.search(r"['’]s ", p["label"]):          # "Pharaoh's daughter" is not Pharaoh
            short = set()
        full = set().union(*(by_name.get(k, set()) for k in p["keys"])) if p["keys"] else set()
        cands = full | set().union(*(by_name.get(k, set()) for k in short)) if short else full
        cos = {eid: sim(p["i"], eid) for eid in cands}
        ranked = sorted((c for c in cos.values() if c is not None), reverse=True)
        for eid in cands:
            # Tradition gives some people other relatives than the text (Peter's father "Jonas" / John,
            # Mary's parents Joachim and Anne / Heli), so a disagreement only lowers the score.
            agree = sum(len(wd_rel[r] & rel[r][eid]) for r in wd_rel)
            clash = sum(1 for r in ("parent", "spouse") if wd_rel[r] and rel[r][eid] and not (wd_rel[r] & rel[r][eid]))
            c = cos[eid]
            calib.append((agree, c, p["label"], eid))
            if agree >= 2 and agree - 0.4 * clash > 0:
                claims[p["i"]].append((agree - 0.4 * clash + (c or 0), eid, f"name + {agree} relatives"))
            elif agree == 1 and c is None and eid in full and not clash:
                claims[p["i"]].append((1, eid, "name + 1 relative (no summary to compare)"))
            elif agree == 1 and c is not None and c >= SIM_WITH_RELATIVE and \
                    (c == ranked[0] and (len(ranked) == 1 or c - ranked[1] >= 0.03) or len(cands) == 1):
                # ... and no other person of the name fits the description clearly better
                # (Jude the Apostle is not Jude the brother of Jesus)
                claims[p["i"]].append((1 + c, eid, f"name + 1 relative + description agrees ({c:.2f})"))
            elif agree == 0 and c is not None and c >= SIM_ALONE and c == ranked[0] and \
                    (len(ranked) == 1 or c - ranked[1] >= SIM_MARGIN):
                claims[p["i"]].append((c, eid, f"name + description agrees ({c:.2f})"))
    taken = {}
    for q, cl in claims.items():
        if not cl:
            continue
        cl.sort(reverse=True)
        if len(cl) > 1 and cl[0][0] == cl[1][0]:
            continue                                 # two of our people fit equally: leave it
        score, eid, how = cl[0]
        if eid in taken and taken[eid][0] >= score:
            continue
        taken[eid] = (score, q, how)
    for eid, (score, q, how) in taken.items():
        found[eid] = (q, how)
    known = {p["i"] for p in people}
    for line in (HERE / "wikidata_overrides.txt").read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            eid, q, why = (x.strip() for x in line.split("|", 2))
            if eid not in names or q != "-" and q not in known:
                sys.exit(f"wikidata_overrides.txt: unknown entity or item in '{line}'")
            found = {e: v for e, v in found.items() if v[0] != q and e != eid}
            if q != "-":
                found[eid] = (q, f"set by hand: {why}")
    return found, {p["i"]: p for p in people}, calib


def main():
    g = sqlite3.connect(HERE / "out" / "graph.sqlite")
    WM.mkdir(exist_ok=True)
    people = json.load(open(WM / "wikidata_bible_people.json"))
    en_all = extracts("en", [p["en"] for p in people if p.get("en")])
    # description check: bge-m3 vectors of "<label>. <summary>" (Workers AI, cached) against the
    # entity vectors made by embed_entities.py
    import numpy as np
    import embed_items
    embed_items.CACHE = HERE / "out" / "wikipedia_cache.npz"
    with_text = [p for p in people if len(en_all.get(p.get("en", ""), "")) >= MIN_CHARS]
    wd_vec = dict(zip((p["i"] for p in with_text), embed_items.Embedder().embed(
        [f"{p['label']}. {' '.join(en_all[p['en']].split())[:700]}" for p in with_text])))
    ids = (HERE / "out" / "entity_vector_ids.txt").read_text().split("\n")
    ent_vec = dict(zip(ids, np.load(HERE / "out" / "entity_vectors.npy")))
    sim = lambda q, eid: float(wd_vec[q] @ ent_vec[eid]) if q in wd_vec and eid in ent_vec else None
    person_q, items, calib = people_ids(g, sim)
    if "--calibrate" in sys.argv:
        for lo, hi, name in ((3, 99, "3+ relatives agree"), (1, 1, "1 relative"), (0, 0, "no relative")):
            v = sorted(c for a, c, _, _ in calib if lo <= a <= hi and c is not None)
            if v:
                print(f"{name:<20} n={len(v):<5} " + "  ".join(f"p{q}={v[int(len(v) * q / 100)]:.2f}" for q in (1, 5, 25, 50, 75, 95)))
    place_q = place_ids(g)
    links = sitelinks(sorted(set(place_q.values())))
    for q, p in items.items():
        links.setdefault(q, {lang: p[lang] for lang in ("hu", "en") if p.get(lang)})

    target = {eid: (q, "OpenBible geocoding link") for eid, q in place_q.items()}
    target.update(person_q)
    text = {lang: extracts(lang, [links[q][lang] for q, _ in target.values() if lang in links.get(q, {})])
            for lang in ("hu", "en")}
    # one English page serving several Wikidata items ("Heber the Kenite" leads to the page on Jael):
    # the text is kept only where the page opens with a name of our item
    shared = defaultdict(set)
    for eid, (q, _) in target.items():
        if "en" in links.get(q, {}):
            shared[text["en"].get(links[q]["en"], "")].add(eid)
    names_en = defaultdict(set)
    for eid, nm in g.execute("SELECT entity_id, name_en FROM entity_names WHERE form <> 'theographic_id'"):
        names_en[eid].add(nm)
    not_about = {eid for body, eids in shared.items() if body and len(eids) > 1 for eid in eids
                 if eid in person_q and not any(nm and nm.lower() in body[:200].lower() for nm in names_en[eid])}
    rows, n = [], defaultdict(int)
    kinds = {i: k for i, k in g.execute("SELECT id, kind FROM entities")}
    for eid, (q, how) in target.items():
        for lang in ("hu", "en"):
            title = links.get(q, {}).get(lang)
            body = text[lang].get(title, "") if title else ""
            if len(body) < MIN_CHARS or eid in not_about:
                continue
            url = f"https://{lang}.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))
            note = f"Wikipedia ({lang}), CC BY-SA 4.0. Wikidata {q}; matched by: {how}."
            rows.append(("entity", eid, f"wikipedia_{lang}", lang, title, body, note, url))
            n[("place" if eid in place_q else "person", lang)] += 1
    g.execute("DELETE FROM descriptions WHERE source LIKE 'wikipedia_%'")
    g.executemany("INSERT OR REPLACE INTO descriptions VALUES (?,?,?,?,?,?,?,?)", rows)
    g.execute("DROP TABLE IF EXISTS entity_wikidata")
    g.execute("CREATE TABLE entity_wikidata (entity_id TEXT PRIMARY KEY, wikidata TEXT, how TEXT)")
    g.executemany("INSERT INTO entity_wikidata VALUES (?,?,?)", [(e, q, h) for e, (q, h) in target.items()])
    g.commit()
    print(f"places with a Wikidata id: {len(place_q)}   people with a Wikidata id: {len(person_q)} "
          f"(of {len(people)} Wikidata items)")
    for k in sorted(n):
        print(f"  {k[0]:<7} {k[1]} summaries: {n[k]}")
    if "--report" in sys.argv:
        name = {i: (a, b) for i, a, b in g.execute("SELECT id, name_en, brief FROM entities")}
        for eid, (q, how) in sorted(person_q.items(), key=lambda x: x[1][1]):
            p = items[q]
            print(f"{name[eid][0]:<16} {(name[eid][1] or '')[:44]:<44} <- {q} {p['label'][:26]:<26} hu={p.get('hu', '-')[:22]:<22} | {how}")


if __name__ == "__main__":
    main()
