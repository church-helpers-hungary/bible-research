#!/usr/bin/env python3
"""Translate every English text of the graph and the lexicon into Hungarian with GPT-6.1 Sol through
OpenAI's Batch API (asynchronous, within 24 h, half price - Aron: "off peak time, slow is fine").

What is translated (each distinct text once, keyed by the SHA-1 of the English):
  brief, summary        one-line and one-paragraph descriptions of people, places, groups (STEPBible TIPNR)
  event_title           the 490 event titles
  easton / smith / isbe / hitchcock / bdb / tipnr     the texts in `descriptions` (graph.sqlite)
  headword              the titles of those articles
  lexdef                lexicon.def_en (Abbott-Smith / BDB outline), markup kept
  gloss                 lexicon.gloss_en where no Hungarian gloss exists yet
Not translated: the hidden Wikipedia texts.

Short texts are packed (up to 25 texts or 3,000 characters per request, JSON in and out); a longer
text goes alone, cut at paragraph ends into parts of at most 6,000 characters. Every text carries the
Hungarian names it must use (names with exactly one Hungarian form in the graph).

State is in pipeline/graph/out/translations.sqlite (texts, requests, batches, translations), so every step
can be repeated:
  build    list the texts and requests (keeps what is already translated)
  sample   translate 2 packs and 2 single texts right now, not batched, to check the pipeline
  advance  collect finished batches, re-queue failed requests, submit the next ones
  watch    `advance` every 10 minutes until nothing is left
  status   counts and cost so far
The API reads translations straight from that file (pipeline/scripts/local_api.py: hu_text). No local model.

Usage:  python3 pipeline/translate-api/translate_all.py build|sample|advance|watch|status
"""
import hashlib
import json
import re
import sqlite3
import sys
import time
import urllib.error
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import oai  # noqa: E402

DB = ROOT / "graph/out/translations.sqlite"
PACK_ITEMS, PACK_CHARS, SINGLE_FROM, PART_CHARS = 25, 3000, 1500, 6000
BATCH_CHARS = 400_000            # source characters per batch file
IN_FLIGHT = 6                    # batches waiting at OpenAI at once (lowered when the queue limit is hit)
MAX_ATTEMPTS = 3

SYSTEM = (
    "You are a translator of Bible reference texts (Bible dictionaries, lexicon entries, short descriptions of "
    "people, places and events) from English into Hungarian. Rules:\n"
    "1. Translate faithfully and completely: add nothing, leave nothing out, do not explain, do not comment.\n"
    "2. Use the vocabulary of the Hungarian Protestant Bible (RÚF 2014 / revised Károli): the LORD = az ÚR, "
    "Gentiles = pogányok, covenant = szövetség, grace = kegyelem, mercy = irgalom, righteousness = igazság, "
    "the Exodus = a kivonulás, apostle = apostol, disciple = tanítvány.\n"
    "3. Biblical names: use the Hungarian Bible form. When NAMES are given, use exactly those (with the right "
    "case ending). Names of people outside the Bible and of modern scholars stay as they are.\n"
    "4. Bible references in Hungarian style: Gen. 6:8 -> 1Móz 6,8; Acts 4:36 -> ApCsel 4,36; Ps. 45:2 -> Zsolt 45,2; "
    "Rom. 11:6 -> Róm 11,6; Mt 5:3 -> Mt 5,3. A reference written like Mat.5.6 or inside a tag stays unchanged.\n"
    "5. Keep unchanged: HTML or XML tags and their attributes, transliterated Hebrew and Greek words, Greek and "
    "Hebrew script, pronunciation guides (ma-no'-a), Strong's numbers, and markers like '[…]'. Keep the paragraph "
    "breaks and numbering of the source.\n"
    "6. A text of kind 'headword', 'gloss', 'event_title' or 'name meaning' is a title or a gloss: translate it as "
    "one, lower case for a common noun, no full stop."
)
PACK_RULE = ("\n7. The input is a JSON object {\"items\": [{\"n\", \"kind\", \"about\", \"names\", \"text\"}]}. 'about' and "
             "'names' are context, not to be translated. Answer with only a JSON object {\"items\": [{\"n\", \"hu\"}]} "
             "holding one entry for every input item, same n.")
SINGLE_RULE = "\n7. Output only the Hungarian text."


def sha(text):
    return hashlib.sha1(text.encode()).hexdigest()


def db():
    c = sqlite3.connect(DB, timeout=120)
    c.executescript("""
    CREATE TABLE IF NOT EXISTS texts (hash TEXT PRIMARY KEY, kind TEXT, about TEXT, names TEXT, en TEXT);
    CREATE TABLE IF NOT EXISTS requests (rid INTEGER PRIMARY KEY, mode TEXT, items TEXT, chars INTEGER,
        status TEXT DEFAULT 'pending', batch_id TEXT, attempt INTEGER DEFAULT 0, note TEXT);
    CREATE TABLE IF NOT EXISTS parts (hash TEXT, part INTEGER, n_parts INTEGER, hu TEXT, PRIMARY KEY (hash, part));
    CREATE TABLE IF NOT EXISTS translations (hash TEXT PRIMARY KEY, hu TEXT, model TEXT, kind TEXT);
    CREATE TABLE IF NOT EXISTS batches (id TEXT PRIMARY KEY, status TEXT, n INTEGER, chars INTEGER,
        created REAL, in_tokens INTEGER DEFAULT 0, out_tokens INTEGER DEFAULT 0, note TEXT);
    """)
    return c


# ---------------------------------------------------------------- build

def collect_texts():
    """[(kind, about, names_dict, english)] - every English text shown by the site."""
    g = sqlite3.connect(ROOT / "graph/out/graph.sqlite")
    b = sqlite3.connect(ROOT / "v2db/out/bible_v2_plan.sqlite")
    hu_of = defaultdict(set)
    for en, hu in g.execute("SELECT name_en, name_hu FROM entities WHERE name_hu IS NOT NULL AND name_hu <> '' AND kind <> 'event'"):
        hu_of[en].add(hu)
    single = {en: next(iter(v)) for en, v in hu_of.items() if len(v) == 1}
    name_re = re.compile(r"[A-Z][a-z]+(?:-[a-z]+)*")

    def names(text, own=None):
        out = dict(own or {})
        for w in dict.fromkeys(name_re.findall(text)):
            if w not in out and w in single and len(out) < 40:
                out[w] = single[w]
        return out

    ent = {i: (en, hu) for i, en, hu in g.execute("SELECT id, name_en, name_hu FROM entities")}
    out = []
    for eid, kind, brief, summary in g.execute("SELECT id, kind, brief, summary FROM entities"):
        en, hu = ent[eid]
        own = {en: hu} if hu and kind != "event" else {}
        if kind == "event":
            out.append(("event_title", "", names(en), en))
            continue
        if brief:
            out.append(("brief", en, names(brief, own), brief))
        if summary:
            out.append(("summary", en, names(summary, own), summary))
    for kind, tid, source, title, text in g.execute(
            "SELECT target_kind, target_id, source, title, text FROM descriptions "
            "WHERE lang = 'en' AND source IN ('easton','smith','isbe','hitchcock','bdb','tipnr')"):
        own = {}
        if kind == "entity" and ent.get(tid, (None, None))[1]:
            own = {ent[tid][0]: ent[tid][1]}
        about = ent[tid][0] if kind == "entity" and tid in ent else title
        out.append(("name meaning" if source == "hitchcock" else source, about, names(text, own), text))
        if source in ("easton", "smith", "isbe") and title:
            out.append(("headword", "", names(title, own), title))
    for strong, lemma, gloss, definition, gloss_hu in b.execute("SELECT strong, lemma, gloss_en, def_en, gloss_hu FROM lexicon"):
        if definition:
            out.append(("lexdef", f"{strong} {lemma or ''} ({gloss or ''})", {}, definition))
        if gloss and not gloss_hu:
            out.append(("gloss", f"{strong} {lemma or ''}", {}, gloss))
    return out


def split_parts(text):
    if len(text) <= PART_CHARS + 1000:
        return [text]
    parts, cur = [], ""
    for para in text.split("\n\n"):
        while len(para) > PART_CHARS:                              # one huge paragraph: cut at a sentence end
            cut = para.rfind(". ", 0, PART_CHARS) + 1 or PART_CHARS
            if cur:
                parts.append(cur)
                cur = ""
            parts.append(para[:cut])
            para = para[cut:].lstrip()
        if cur and len(cur) + len(para) + 2 > PART_CHARS:
            parts.append(cur)
            cur = para
        else:
            cur = cur + "\n\n" + para if cur else para
    if cur:
        parts.append(cur)
    return parts


def build():
    c = db()
    seen = {h for (h,) in c.execute("SELECT hash FROM texts")}
    done = {h for (h,) in c.execute("SELECT hash FROM translations")}
    queued = set()
    for (items,) in c.execute("SELECT items FROM requests WHERE status IN ('pending','submitted')"):
        queued |= {i[0] for i in json.loads(items)}
    new = {}
    for kind, about, names, en in collect_texts():
        en = en.strip()
        h = sha(en)
        if en and h not in new:
            new[h] = (kind, about, names, en)
    c.executemany("INSERT OR REPLACE INTO texts VALUES (?,?,?,?,?)",
                  [(h, k, a, json.dumps(n, ensure_ascii=False), e) for h, (k, a, n, e) in new.items() if h not in seen])
    todo = [(h, v) for h, v in new.items() if h not in done and h not in queued]
    todo.sort(key=lambda x: ({"brief": 0, "event_title": 0, "name meaning": 1, "headword": 1, "gloss": 1, "summary": 2,
                              "easton": 3, "smith": 4, "bdb": 5, "lexdef": 6, "isbe": 7, "tipnr": 8}.get(x[1][0], 9), x[1][0]))
    pack, pack_chars, n_req = [], 0, 0

    def flush():
        nonlocal pack, pack_chars, n_req
        if pack:
            c.execute("INSERT INTO requests (mode, items, chars) VALUES ('pack', ?, ?)", (json.dumps(pack), pack_chars))
            n_req += 1
        pack, pack_chars = [], 0

    last_kind = None
    for h, (kind, about, names, en) in todo:
        if len(en) >= SINGLE_FROM:
            parts = split_parts(en)
            for k in range(len(parts)):
                c.execute("INSERT INTO requests (mode, items, chars) VALUES ('single', ?, ?)",
                          (json.dumps([[h, k, len(parts)]]), len(parts[k])))
                n_req += 1
            continue
        if kind != last_kind or len(pack) >= PACK_ITEMS or pack_chars + len(en) > PACK_CHARS:
            flush()
        pack.append([h, 0, 1])
        pack_chars += len(en)
        last_kind = kind
    flush()
    c.commit()
    chars = sum(len(v[3]) for _, v in todo)
    print(f"{len(new)} distinct texts ({sum(len(v[3]) for v in new.values()):,} characters); "
          f"{len(done & set(new))} already translated; queued now: {len(todo)} texts, {chars:,} characters, {n_req} requests")
    by_kind = defaultdict(lambda: [0, 0])
    for _, (kind, _, _, en) in todo:
        by_kind[kind][0] += 1
        by_kind[kind][1] += len(en)
    for k, (n, ch) in sorted(by_kind.items(), key=lambda x: -x[1][1]):
        print(f"  {k:<14} {n:>6} texts {ch:>11,} characters")
    print(f"estimated cost in batch mode: about ${chars / 1000 * 0.0054 / 2:.0f} (measured $0.0054 per 1,000 characters at full price)")


# ---------------------------------------------------------------- requests

def body_of(c, mode, items):
    rows = {h: r for h, *r in c.execute("SELECT hash, kind, about, names, en FROM texts WHERE hash IN (%s)" %
                                        ",".join("?" * len(items)), [i[0] for i in items])}
    if mode == "pack":
        payload = {"items": [{"n": n, "kind": rows[h][0], "about": rows[h][1], "names": json.loads(rows[h][2]),
                              "text": rows[h][3]} for n, (h, _, _) in enumerate(items)]}
        return {"model": oai.MODEL, "max_completion_tokens": 16000, "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": SYSTEM + PACK_RULE},
                             {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]}
    h, k, n = items[0]
    kind, about, names, en = rows[h]
    part = split_parts(en)[k] if n > 1 else en
    names = {a: b for a, b in json.loads(names).items() if a in part}
    head = (f"(Context, not to be translated: {kind} text about \"{about}\""
            + (f", part {k + 1} of {n}" if n > 1 else "") + ".)\n")
    if names:
        head += "NAMES: " + "; ".join(f"{a} = {b}" for a, b in names.items()) + "\n"
    return {"model": oai.MODEL, "max_completion_tokens": 32000,
            "messages": [{"role": "system", "content": SYSTEM + SINGLE_RULE}, {"role": "user", "content": head + "TEXT:\n" + part}]}


def store(c, rid, mode, items, text, finish):
    """Save one answer. Returns None when fine, else the reason it is not usable."""
    if finish != "stop" or not text:
        return f"finish_reason={finish}"
    if mode == "pack":
        try:
            got = {int(x["n"]): str(x["hu"]).strip() for x in json.loads(text)["items"]}
        except Exception as err:
            return f"bad JSON: {err!r}"
        if set(got) != set(range(len(items))) or not all(got.values()):
            return f"{len(got)} answers for {len(items)} items"
        for n, (h, _, _) in enumerate(items):
            kind = c.execute("SELECT kind FROM texts WHERE hash = ?", (h,)).fetchone()[0]
            c.execute("INSERT OR REPLACE INTO translations VALUES (?,?,?,?)", (h, got[n], oai.MODEL, kind))
        return None
    h, k, n = items[0]
    en = c.execute("SELECT en FROM texts WHERE hash = ?", (h,)).fetchone()[0]
    src = split_parts(en)[k] if n > 1 else en
    if len(text) < 0.55 * len(src):
        return f"too short: {len(text)} for {len(src)} characters"
    c.execute("INSERT OR REPLACE INTO parts VALUES (?,?,?,?)", (h, k, n, text.strip()))
    have = c.execute("SELECT part, hu FROM parts WHERE hash = ? ORDER BY part", (h,)).fetchall()
    if len(have) == n:
        kind = c.execute("SELECT kind FROM texts WHERE hash = ?", (h,)).fetchone()[0]
        c.execute("INSERT OR REPLACE INTO translations VALUES (?,?,?,?)", (h, "\n\n".join(p for _, p in have), oai.MODEL, kind))
    return None


def requeue(c, rid, mode, items, attempt, why):
    """A failed request goes back to the queue; a failed pack is split into one request per text."""
    if attempt + 1 >= MAX_ATTEMPTS:
        c.execute("UPDATE requests SET status = 'failed', note = ? WHERE rid = ?", (why, rid))
        return
    if mode == "pack" and len(items) > 1:
        c.execute("UPDATE requests SET status = 'split', note = ? WHERE rid = ?", (why, rid))
        half = len(items) // 2
        for chunk in (items[:half], items[half:]):
            c.execute("INSERT INTO requests (mode, items, chars, attempt) VALUES ('pack', ?, 0, ?)", (json.dumps(chunk), attempt + 1))
    else:
        c.execute("UPDATE requests SET status = 'pending', batch_id = NULL, attempt = ?, note = ? WHERE rid = ?", (attempt + 1, why, rid))


# ---------------------------------------------------------------- batch API

def submit(c, limit_chars=BATCH_CHARS):
    rows, chars = [], 0
    for rid, mode, items, ch in c.execute("SELECT rid, mode, items, chars FROM requests WHERE status = 'pending' ORDER BY rid"):
        rows.append((rid, mode, json.loads(items)))
        chars += ch or 1000
        if chars >= limit_chars:
            break
    if not rows:
        return None
    lines = "\n".join(json.dumps({"custom_id": f"r{rid}", "method": "POST", "url": "/v1/chat/completions",
                                  "body": body_of(c, mode, items)}, ensure_ascii=False) for rid, mode, items in rows)
    boundary = "----bible" + sha(str(time.time()))[:16]
    data = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"purpose\"\r\n\r\nbatch\r\n"
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"batch.jsonl\"\r\n"
            f"Content-Type: application/jsonl\r\n\r\n").encode() + lines.encode() + f"\r\n--{boundary}--\r\n".encode()
    file_id = json.loads(oai.request("/files", raw=data, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}))["id"]
    batch = json.loads(oai.request("/batches", {"input_file_id": file_id, "endpoint": "/v1/chat/completions",
                                                "completion_window": "24h"}))
    c.execute("INSERT INTO batches (id, status, n, chars, created) VALUES (?,?,?,?,?)",
              (batch["id"], batch["status"], len(rows), chars, time.time()))
    c.executemany("UPDATE requests SET status = 'submitted', batch_id = ? WHERE rid = ?", [(batch["id"], r[0]) for r in rows])
    c.commit()
    return batch["id"], len(rows), chars


def collect(c):
    """Look at every open batch; store finished answers. Returns (open batches, queue limit hit?)."""
    open_n, limited = 0, False
    for bid, in c.execute("SELECT id FROM batches WHERE status NOT IN ('done','failed','expired','cancelled')").fetchall():
        b = json.loads(oai.request(f"/batches/{bid}"))
        status = b["status"]
        if status in ("validating", "in_progress", "finalizing", "cancelling"):
            c.execute("UPDATE batches SET status = ? WHERE id = ?", (status, bid))
            open_n += 1
            continue
        reqs = {rid: (mode, json.loads(items), attempt) for rid, mode, items, attempt in
                c.execute("SELECT rid, mode, items, attempt FROM requests WHERE batch_id = ? AND status = 'submitted'", (bid,))}
        note, tin, tout, seen = "", 0, 0, set()
        if status == "failed":
            note = json.dumps(b.get("errors"))[:400]
            limited = limited or "limit" in note.lower()
            for rid in reqs:                                          # nothing ran: back to the queue, same attempt
                c.execute("UPDATE requests SET status = 'pending', batch_id = NULL WHERE rid = ?", (rid,))
        else:                                                         # completed / expired / cancelled: take what exists
            for fid in (b.get("output_file_id"), b.get("error_file_id")):
                if not fid:
                    continue
                for line in oai.request(f"/files/{fid}/content").decode().splitlines():
                    if not line.strip():
                        continue
                    o = json.loads(line)
                    rid = int(o["custom_id"][1:])
                    if rid not in reqs:
                        continue
                    seen.add(rid)
                    mode, items, attempt = reqs[rid]
                    body = (o.get("response") or {}).get("body") or {}
                    if o.get("error") or (o.get("response") or {}).get("status_code") != 200:
                        requeue(c, rid, mode, items, attempt, json.dumps(o.get("error") or body.get("error"))[:200])
                        continue
                    u = body.get("usage", {})
                    tin, tout = tin + u.get("prompt_tokens", 0), tout + u.get("completion_tokens", 0)
                    ch = body["choices"][0]
                    why = store(c, rid, mode, items, (ch["message"].get("content") or "").strip(), ch.get("finish_reason"))
                    if why:
                        requeue(c, rid, mode, items, attempt, why)
                    else:
                        c.execute("UPDATE requests SET status = 'done' WHERE rid = ?", (rid,))
            for rid in set(reqs) - seen:                               # expired before it ran
                c.execute("UPDATE requests SET status = 'pending', batch_id = NULL WHERE rid = ?", (rid,))
        c.execute("UPDATE batches SET status = ?, in_tokens = ?, out_tokens = ?, note = ? WHERE id = ?",
                  ("done" if status == "completed" else status, tin, tout, note, bid))
        c.commit()
    c.commit()                    # also the status updates of batches still running: never sleep inside a transaction
    return open_n, limited


def advance(c, state):
    open_n, limited = collect(c)
    if limited:
        state["in_flight"] = max(1, open_n)                            # the account's batch queue is full
    sent = 0
    while open_n < state["in_flight"]:
        try:
            got = submit(c)
        except urllib.error.HTTPError as err:
            print(f"submit refused: {err.code} {err.read().decode()[:300]}")
            break
        if not got:
            break
        open_n += 1
        sent += 1
    return open_n, sent


def status(c):
    t = dict(c.execute("SELECT status, COUNT(*) FROM requests GROUP BY 1").fetchall())
    n_texts = c.execute("SELECT COUNT(*) FROM texts").fetchone()[0]
    n_done = c.execute("SELECT COUNT(*) FROM translations").fetchone()[0]
    tin, tout = c.execute("SELECT COALESCE(SUM(in_tokens),0), COALESCE(SUM(out_tokens),0) FROM batches").fetchone()
    cost = (tin * oai.PRICE_IN + tout * oai.PRICE_OUT) / 1e6 / 2
    b = dict(c.execute("SELECT status, COUNT(*) FROM batches GROUP BY 1").fetchall())
    print(f"[{time.strftime('%Y-%m-%d %H:%M')}] texts translated {n_done} of {n_texts}; requests {t}; batches {b}; "
          f"tokens in {tin:,} out {tout:,}; batch cost so far about ${cost:.2f}", flush=True)
    return t


def sample(c):
    """Four requests right now at full price: is the answer usable and does it parse?"""
    picks = []
    for mode, kind in (("pack", "brief"), ("pack", "lexdef"), ("single", "easton"), ("single", "isbe")):
        for rid, items, attempt in c.execute("SELECT rid, items, attempt FROM requests WHERE status = 'pending' AND mode = ? ORDER BY rid", (mode,)):
            items = json.loads(items)
            if c.execute("SELECT kind FROM texts WHERE hash = ?", (items[0][0],)).fetchone()[0] == kind:
                picks.append((rid, mode, items, attempt))
                break
    for rid, mode, items, attempt in picks:
        body = body_of(c, mode, items)
        out = json.loads(oai.request("/chat/completions", body))
        ch = out["choices"][0]
        text = (ch["message"].get("content") or "").strip()
        why = store(c, rid, mode, items, text, ch.get("finish_reason"))
        c.execute("UPDATE requests SET status = ? WHERE rid = ?", ("done" if not why else "pending", rid))
        c.commit()
        u = out["usage"]
        print(f"\n== request {rid} ({mode}, {len(items)} item(s)): {'OK' if not why else 'NOT USABLE: ' + why}; "
              f"tokens {u['prompt_tokens']} in / {u['completion_tokens']} out")
        for h, _, _ in items[:4]:
            en = c.execute("SELECT en FROM texts WHERE hash = ?", (h,)).fetchone()[0]
            hu = c.execute("SELECT hu FROM translations WHERE hash = ?", (h,)).fetchone()
            print(f"   EN: {en[:230]!r}\n   HU: {(hu[0] if hu else text)[:230]!r}")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    c = db()
    if cmd == "build":
        build()
    elif cmd == "sample":
        sample(c)
    elif cmd == "status":
        status(c)
    elif cmd in ("advance", "watch"):
        import fcntl
        lock = open(DB.with_suffix(".lock"), "w")
        try:                                              # one collector at a time
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            sys.exit("Another `watch` or `advance` is already running (see pipeline/translate-api/output/watch.log). "
                     "Use `status` to look at progress.")
        state = {"in_flight": IN_FLIGHT}
        while True:
            open_n, sent = advance(c, state)
            t = status(c)
            if cmd == "advance" or (not open_n and not t.get("pending") and not t.get("submitted")):
                break
            time.sleep(600)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
