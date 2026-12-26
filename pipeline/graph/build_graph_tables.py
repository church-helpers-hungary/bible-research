#!/usr/bin/env python3
"""Build the graph link tables (graph phase, step 1).

Reads the downloaded sources in pipeline/graph/src/ and writes pipeline/graph/out/graph.sqlite:

  cross_refs      verse -> verse, with votes            (OpenBible, CC BY 4.0)
  entities        people, places, groups, events, ...   (STEPBible TIPNR CC BY 4.0;
                                                         events: Theographic CC BY-SA 4.0)
  entity_names    every name form of an entity with its Strong's number
  entity_links    child_of / sibling_of / partner_of / member_of / founded_by /
                  took_part_in / happened_at / part_of
  verse_entities  which entity is named in which verse (and by which Strong's number)
  graph_report    counts and everything that could not be matched

Nothing is guessed: a reference that is not a verse of ours, a relative that is not
in the source, or a Theographic record with no clear TIPNR counterpart is counted in
graph_report and left out.

Usage:  python3 pipeline/graph/build_graph_tables.py
"""
import collections
import json
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
OUT = ROOT / "out" / "graph.sqlite"
BIBLE_DB = ROOT.parent / "v2db" / "out" / "bible_v2_plan.sqlite"

# TIPNR book codes -> the OSIS codes used in our verses table
BOOKS = dict(zip(
    "Gen Exo Lev Num Deu Jos Jdg Rut 1Sa 2Sa 1Ki 2Ki 1Ch 2Ch Ezr Neh Est Job Psa Pro "
    "Ecc Sng Isa Jer Lam Ezk Dan Hos Jol Amo Oba Jon Mic Nam Hab Zep Hag Zec Mal Mat "
    "Mrk Luk Jhn Act Rom 1Co 2Co Gal Eph Php Col 1Th 2Th 1Ti 2Ti Tit Phm Heb Jas 1Pe "
    "2Pe 1Jn 2Jn 3Jn Jud Rev".split(),
    "Gen Exod Lev Num Deut Josh Judg Ruth 1Sam 2Sam 1Kgs 2Kgs 1Chr 2Chr Ezra Neh Esth "
    "Job Ps Prov Eccl Song Isa Jer Lam Ezek Dan Hos Joel Amos Obad Jonah Mic Nah Hab "
    "Zeph Hag Zech Mal Matt Mark Luke John Acts Rom 1Cor 2Cor Gal Eph Phil Col 1Thess "
    "2Thess 1Tim 2Tim Titus Phlm Heb Jas 1Pet 2Pet 1John 2John 3John Jude Rev".split()))

REPORT = collections.OrderedDict()


def note(key, value):
    REPORT[key] = value


def base_strong(s):
    """'H0175' / 'H1446G' -> 'H175' / 'H1446' (the form our lexicon and tokens use)."""
    m = re.match(r"([HG])0*(\d+)", s.strip())
    return f"{m.group(1)}{m.group(2)}" if m else None


def to_osis(ref):
    # a trailing letter (Exo.7.10a) marks the 1st, 2nd... occurrence inside one verse
    m = re.fullmatch(r"([1-4]?[A-Za-z]+)\.(\d+)\.(\d+)[a-z]?", ref.strip())
    if not m or m.group(1) not in BOOKS:
        return None
    # verse 0 is a psalm title; in our (English) numbering the title belongs to verse 1
    return f"{BOOKS[m.group(1)]}.{int(m.group(2))}.{max(1, int(m.group(3)))}"


def strip_markup(text):
    text = re.sub(r"<br\s*/?>", " ", text)
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"\s+", " ", text).strip()


# ───────────────────────── our own Bible data ─────────────────────────

def load_bible():
    db = sqlite3.connect(BIBLE_DB)
    verses = {r[0] for r in db.execute("SELECT DISTINCT osis_id FROM verses")}
    verse_strongs = {}
    for osis, tokens in db.execute("SELECT osis_id, tokens FROM verse_tokens"):
        verse_strongs[osis] = {t.get("strong") for t in json.loads(tokens)}
    hu_names = {s: g for s, g in db.execute(
        "SELECT strong, gloss_hu FROM lexicon WHERE gloss_hu_source='name' AND gloss_hu<>''")}
    db.close()
    return verses, verse_strongs, hu_names


# ───────────────────────── OpenBible cross-references ─────────────────────────

def build_cross_refs(out, verses):
    path = SRC / "openbible_xrefs" / "cross_references.txt"
    rows, bad = [], 0
    with open(path, encoding="utf-8") as fh:
        next(fh)
        for line in fh:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 3:
                continue
            src, dst, votes = parts[0], parts[1], int(parts[2])
            dst_from, _, dst_to = dst.partition("-")
            if src not in verses or dst_from not in verses or (dst_to and dst_to not in verses):
                bad += 1
                continue
            rows.append((src, dst_from, dst_to or None, votes))
    out.execute("""CREATE TABLE cross_refs (from_osis TEXT, to_osis TEXT, to_end_osis TEXT,
                   votes INTEGER, PRIMARY KEY (from_osis, to_osis, to_end_osis))""")
    out.executemany("INSERT OR IGNORE INTO cross_refs VALUES (?,?,?,?)", rows)
    out.execute("CREATE INDEX cross_refs_to ON cross_refs(to_osis)")
    note("cross_refs.loaded", len(rows))
    note("cross_refs.skipped_verse_not_ours", bad)
    note("cross_refs.with_positive_votes", sum(1 for r in rows if r[3] > 0))


# ───────────────────────── STEPBible TIPNR ─────────────────────────

KIND = {"Male": "person", "Female": "person", "Place": "place", "Group": "group",
        "Supernatural": "being"}


def parse_tipnr():
    lines = (SRC / "tipnr" / "TIPNR.txt").read_text(encoding="utf-8-sig").split("\n")
    records, cur = [], None
    for i, line in enumerate(lines):
        if i < 150:
            continue                      # licence text and field descriptions
        if line.startswith("$=========="):
            cur = {"section": line.strip("$=\t ").strip(), "head": None, "names": [], "notes": {}}
            records.append(cur)
        elif cur is None or not line.strip():
            continue
        elif cur["head"] is None:
            cur["head"] = [f.strip() for f in line.split("\t")]
        elif line.startswith("– Total"):
            continue
        elif line.startswith("–"):
            cur["names"].append([f.strip() for f in line.split("\t")])
        elif line.startswith("@"):
            key, _, value = line.partition("=")
            cur["notes"][key.strip("@ ")] = value.strip().strip("\t")
    return [r for r in records if r["head"] and "EXCLUDED" not in r["section"]]


def split_people(field):
    """'Amram@Exo.6.18-1Ch + Jochebed@Exo.6.20-Num' -> [(name, flag), ...]"""
    result = []
    for part in re.split(r"\s*[+,]\s*", field):
        part = part.strip()
        if not part or "@" not in part:
            continue
        flag = "".join(re.findall(r"\(([^)]*)\)", part))
        result.append((re.sub(r"\([^)]*\)", "", part).strip(), flag))
    return result


def build_tipnr(out, verses, verse_strongs, hu_names):
    records = parse_tipnr()
    out.executescript("""
      CREATE TABLE entities (id TEXT PRIMARY KEY, kind TEXT, name_en TEXT, name_hu TEXT,
        gender TEXT, strong TEXT, brief TEXT, summary TEXT, article TEXT,
        lat REAL, lon REAL, first_osis TEXT, start_year INTEGER, verse_count INTEGER,
        source TEXT);
      CREATE TABLE entity_names (entity_id TEXT, name_en TEXT, strong TEXT, strong_full TEXT,
        lemma TEXT, form TEXT);
      CREATE TABLE entity_links (from_id TEXT, rel TEXT, to_id TEXT, uncertain INTEGER,
        source TEXT, PRIMARY KEY (from_id, rel, to_id));
      CREATE TABLE verse_entities (osis_id TEXT, entity_id TEXT, strong TEXT, source TEXT,
        via TEXT, PRIMARY KEY (osis_id, entity_id, strong));
    """)

    by_name = {}                 # 'Aaron@Exo.4.14-Heb' -> entity id
    for rec in records:
        by_name[rec["head"][0].split("=")[0]] = rec["head"][0]

    kinds = collections.Counter()
    stats = collections.Counter()
    groups = {}
    for rec in records:
        head = rec["head"] + [""] * 9
        eid = head[0]
        label, _, ustrong = eid.partition("=")
        typ = head[8].strip() or ("Place" if rec["section"].startswith("PLACE") else "Other")
        kind = KIND.get(typ, "other")
        kinds[kind] += 1
        strong = base_strong(ustrong)
        name_en = label.split("@")[0].split("|")[-1].replace("_", " ")
        first = to_osis(re.sub(r"-.*$", "", label.split("@")[1])) if "@" in label else None
        lat = lon = None
        if kind == "place":
            m = re.search(r"@(-?\d+\.\d+),(-?\d+\.\d+)", head[4])
            if m:
                lat, lon = float(m.group(1)), float(m.group(2))
        out.execute("INSERT INTO entities VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            eid, kind, name_en, hu_names.get(strong), typ if kind == "person" else None,
            strong, rec["notes"].get("Brief") or head[1] or None,
            strip_markup(head[7].lstrip("#")) or None,
            strip_markup(rec["notes"].get("Article", "")) or None,
            lat, lon, first, None, 0, "tipnr"))

        # name forms and the verses where each one stands
        for name in rec["names"]:
            name += [""] * 5
            form = name[0].lstrip("– ").strip()
            dstrong = name[2].split("«")[0].strip()
            lemma = name[2].split("=")[-1].strip() if "=" in name[2] else None
            b = base_strong(dstrong)
            out.execute("INSERT INTO entity_names VALUES (?,?,?,?,?,?)", (
                eid, re.sub(r"\s*=.*$", "", name[3]).strip(), b, dstrong, lemma, form))
            for ref in name[4].split(";"):
                ref = ref.strip()
                if not ref or ref == "etc":
                    continue
                osis = to_osis(ref)
                if ref.startswith("LXX"):
                    stats["refs_lxx_only"] += 1
                elif osis is None or osis not in verses:
                    stats["refs_not_a_verse_of_ours"] += 1
                else:
                    if b and b in verse_strongs.get(osis, ()):
                        stats["refs_word_found_in_verse"] += 1
                    else:
                        stats["refs_word_not_found_in_verse"] += 1
                    # 'Group' / 'Form' rows are words for the people descended from this
                    # person (Ἰουδαῖος "Jew" under Judah): the verse does not name the person
                    via = "group" if form.startswith(("Group", "Form")) else "name"
                    stats[f"refs_via_{via}"] += 1
                    out.execute("INSERT OR IGNORE INTO verse_entities VALUES (?,?,?,?,?)",
                                (osis, eid, b or "", "tipnr", via))

        # family, tribe, founders
        def link(a, rel, b, flag=""):
            out.execute("INSERT OR IGNORE INTO entity_links VALUES (?,?,?,?,?)",
                        (a, rel, b, 1 if "?" in flag else 0, "tipnr"))


        def resolve(name):
            target = by_name.get(name)
            if target is None:
                stats["relatives_not_in_source"] += 1
            return target

        if kind in ("person", "group", "being"):
            for name, flag in split_people(head[2]):
                target = resolve(name)
                if target:
                    link(eid, "descendant_of" if flag.strip("?") in ("d", "a") else "child_of",
                         target, flag)
            for name, flag in split_people(head[3]):
                target = resolve(name)
                if target and target != eid:      # stored once, smaller id first
                    link(min(eid, target), "sibling_of", max(eid, target), flag)
            for name, flag in split_people(head[4]):
                target = resolve(name)
                if target and target != eid:      # stored once, smaller id first
                    link(min(eid, target), "partner_of", max(eid, target), flag)
            tribe = head[6].strip()
            if tribe and tribe != ">":
                gname = re.sub(r"\(\?\)", "", tribe).strip()
                gid = groups.setdefault(gname, f"group:{gname}")
                link(eid, "member_of", gid, tribe)
        elif kind == "place":
            for name, flag in split_people(head[2]):
                target = resolve(name)
                if target:
                    link(eid, "founded_by", target, flag)

    for gname, gid in groups.items():
        out.execute("INSERT INTO entities (id, kind, name_en, source) VALUES (?,?,?,?)",
                    (gid, "group", gname, "tipnr"))
    out.execute("""UPDATE entities SET verse_count =
                   (SELECT COUNT(DISTINCT osis_id) FROM verse_entities v
                    WHERE v.entity_id = entities.id AND v.via = 'name')""")
    for k, v in sorted(kinds.items()):
        note(f"tipnr.entities.{k}", v)
    for rel, n in out.execute("SELECT rel, COUNT(*) FROM entity_links GROUP BY rel ORDER BY rel"):
        note(f"tipnr.links_{rel}", n)
    note("tipnr.entities.tribe_or_nation_groups", len(groups))
    for k, v in sorted(stats.items()):
        note(f"tipnr.{k}", v)
    note("tipnr.entities_with_hungarian_name",
         out.execute("SELECT COUNT(*) FROM entities WHERE name_hu IS NOT NULL").fetchone()[0])
    note("tipnr.places_with_coordinates",
         out.execute("SELECT COUNT(*) FROM entities WHERE lat IS NOT NULL").fetchone()[0])


# ───────────────────────── Theographic: events ─────────────────────────

def norm(name):
    return re.sub(r"[^a-z]", "", name.lower())


def build_theographic(out, verses):
    tg = SRC / "theographic"
    load = lambda f: json.loads((tg / f"{f}.json").read_text(encoding="utf-8"))
    verse_osis = {r["id"]: r["fields"].get("osisRef") for r in load("verses")}

    # our entities, indexed by every English name form
    ent_verses = collections.defaultdict(set)
    for osis, eid in out.execute("SELECT osis_id, entity_id FROM verse_entities WHERE via='name'"):
        ent_verses[eid].add(osis)
    names = collections.defaultdict(set)
    kind_of = {}
    for eid, kind, name in out.execute("SELECT id, kind, name_en FROM entities"):
        kind_of[eid] = kind
        names[norm(name)].add(eid)
    for eid, name in out.execute("SELECT entity_id, name_en FROM entity_names"):
        for part in re.split(r"[,;/]", name):
            if norm(part):
                names[norm(part)].add(eid)

    def match(records, name_fields, kinds, label):
        """Theographic record id -> our entity id, by shared name AND shared verses."""
        result, counts = {}, collections.Counter()
        for rec in records:
            f = rec["fields"]
            vs = {verse_osis.get(v) for v in f.get("verses", [])} - {None}
            cands = set()
            for field in name_fields:
                value = f.get(field) or ""
                for part in re.split(r"[,;/]", value if isinstance(value, str) else " ".join(value)):
                    cands |= {e for e in names.get(norm(part), ()) if kind_of[e] in kinds}
            scored = sorted(((len(vs & ent_verses[e]), e) for e in cands), reverse=True)
            if not scored or scored[0][0] == 0:
                counts["no_match"] += 1
            elif len(scored) > 1 and scored[1][0] == scored[0][0]:
                counts["ambiguous"] += 1
            else:
                result[rec["id"]] = scored[0][1]
                counts["matched"] += 1
        for k in ("matched", "ambiguous", "no_match"):
            note(f"theographic.{label}.{k}", counts[k])
        return result

    people = match(load("people"), ["name", "displayTitle", "alsoCalled"],
                   ("person", "being", "group"), "people")
    places = match(load("places"), ["displayTitle", "kjvName", "esvName", "otherNames", "aliases"],
                   ("place",), "places")

    for tid, eid in list(people.items()) + list(places.items()):
        out.execute("INSERT OR IGNORE INTO entity_names VALUES (?,?,?,?,?,?)",
                    (eid, tid, None, None, None, "theographic_id"))

    # birth / death years for matched people
    for rec in load("people"):
        eid, f = people.get(rec["id"]), rec["fields"]
        if eid and f.get("minYear") is not None:
            out.execute("UPDATE entities SET start_year=? WHERE id=?", (f["minYear"], eid))

    events = load("events")
    event_id = {r["id"]: f"event:{r['fields']['eventID']}" for r in events}
    stats = collections.Counter()
    for rec in events:
        f = rec["fields"]
        eid = event_id[rec["id"]]
        vs = sorted({verse_osis.get(v) for v in f.get("verses", [])} - {None})
        vs = [v for v in vs if v in verses]
        year = None
        m = re.match(r"-?\d+", str(f.get("startDate", "")))
        if m:
            year = int(m.group(0))
        out.execute("""INSERT INTO entities (id, kind, name_en, first_osis, start_year,
                       verse_count, source) VALUES (?,?,?,?,?,?,?)""",
                    (eid, "event", f["title"], vs[0] if vs else None, year, len(vs), "theographic"))
        for v in vs:
            out.execute("INSERT OR IGNORE INTO verse_entities VALUES (?,?,?,?,?)",
                        (v, eid, "", "theographic", "event"))
        for field, rel, mapping in (("participants", "took_part_in", people),
                                    ("locations", "happened_at", places)):
            for tid in f.get(field, []):
                target = mapping.get(tid)
                if target is None:
                    stats[f"{rel}_dropped_unmatched"] += 1
                    continue
                a, b = (target, eid) if rel == "took_part_in" else (eid, target)
                out.execute("INSERT OR IGNORE INTO entity_links VALUES (?,?,?,?,?)",
                            (a, rel, b, 0, "theographic"))
                stats[f"{rel}_links"] += 1
        for tid in f.get("partOf", []):
            if tid in event_id:
                out.execute("INSERT OR IGNORE INTO entity_links VALUES (?,?,?,?,?)",
                            (eid, "part_of", event_id[tid], 0, "theographic"))
                stats["part_of_links"] += 1
    note("theographic.events", len(events))
    for k, v in sorted(stats.items()):
        note(f"theographic.events.{k}", v)


# ───────────────────────── main ─────────────────────────

def main():
    OUT.parent.mkdir(exist_ok=True)
    if OUT.exists():
        OUT.unlink()
    verses, verse_strongs, hu_names = load_bible()
    out = sqlite3.connect(OUT)
    build_cross_refs(out, verses)
    build_tipnr(out, verses, verse_strongs, hu_names)
    build_theographic(out, verses)
    out.executescript("""
      CREATE INDEX entity_names_e ON entity_names(entity_id);
      CREATE INDEX entity_names_s ON entity_names(strong);
      CREATE INDEX entity_links_to ON entity_links(to_id);
      CREATE INDEX verse_entities_e ON verse_entities(entity_id);
      CREATE TABLE graph_report (key TEXT PRIMARY KEY, value INTEGER);
    """)
    for table in ("cross_refs", "entities", "entity_names", "entity_links", "verse_entities"):
        note(f"rows.{table}", out.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    out.executemany("INSERT INTO graph_report VALUES (?,?)", REPORT.items())
    out.commit()
    out.close()
    width = max(len(k) for k in REPORT)
    for k, v in REPORT.items():
        print(f"{k:<{width}}  {v:>8,}")
    print(f"\nwritten: {OUT}")


if __name__ == "__main__":
    main()
