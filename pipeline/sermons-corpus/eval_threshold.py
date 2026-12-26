#!/usr/bin/env python3
"""Choose SERMON_MIN_COS: best sermon-chunk cosine for questions a sermon should answer (ON) and for
questions no sermon is about (OFF). Query vectors come from Workers AI (as in the API); no local model.

Usage:  python3 pipeline/sermons-corpus/eval_threshold.py
"""
import os
from pathlib import Path

import requests

ON = [
    "Hogyan bocsássak meg annak, aki megbántott?", "Mit tegyek, ha szorongok és félek a jövőtől?",
    "Miért engedi meg Isten a szenvedést?", "Hogyan imádkozzak, ha nem kapok választ?",
    "Mit jelent újjászületni?", "Hogyan győzhetem le a kísértést?", "A Szentlélek vezetése a mindennapokban",
    "Mi a hit általi megigazulás?", "Jézus feltámadásának jelentősége", "Hogyan neveljük hitben a gyermekeinket?",
    "a tékozló fiú hazatérése", "Mit tanít a Biblia a pénzről és a gazdagságról?", "gyász és vigasztalás",
    "Isten kegyelme a bűnösök iránt", "Hogyan lehet bizonyosságom az üdvösségről?", "házasság és hűség",
    "a kereszt értelme", "Jób szenvedése és türelme", "salvation by faith alone", "how to pray when God is silent",
    "megtérés és bűnbánat", "Mi az egyház feladata a világban?", "karácsony üzenete", "a halál utáni élet",
]
OFF = [
    "Hány fejezet van Máté evangéliumában?", "Ki volt Dávid apja?", "Hogyan telepítsek Python csomagot?",
    "budapesti időjárás holnap", "a foci világbajnokság döntője", "paprikás csirke recept",
    "Melyik a legnagyobb bolygó?", "Jeruzsálem földrajzi koordinátái", "héber ábécé betűi",
    "Mikor írták a Jelenések könyvét?", "best laptop for programming", "Mózes 4. könyve 7. fejezet",
]


def main():
    for line in Path("~/.upcloud.env").expanduser().read_text().splitlines():
        if line.startswith("export ") and "=" in line:
            k, v = line[7:].strip().split("=", 1)
            os.environ.setdefault(k, v.strip().strip('"').strip("'"))
    s = requests.Session()
    cf = {"Authorization": f"Bearer {os.environ['CLOUDFLARE_API_TOKEN']}"}
    acct = s.get("https://api.cloudflare.com/client/v4/accounts", headers=cf, timeout=15).json()["result"][0]["id"]
    qurl, qh = os.environ["QDRANT_URL"].rstrip("/"), {"api-key": os.environ["QDRANT_API_KEY"]}
    scores = {}
    for name, qs in (("ON", ON), ("OFF", OFF)):
        vecs = s.post(f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/@cf/baai/bge-m3",
                      headers=cf, json={"text": qs}, timeout=60).json()["result"]["data"]
        print(f"\n== {name} ==")
        scores[name] = []
        for q, v in zip(qs, vecs):
            res = s.post(f"{qurl}/collections/sermons_bge_m3_1024/points/search", headers=qh, timeout=30,
                         json={"vector": v, "limit": 3, "with_payload": ["author", "title", "text"],
                               "params": {"exact": True}}).json()["result"]
            scores[name].append(res[0]["score"])
            print(f"{res[0]['score']:.3f} {res[2]['score']:.3f}  {q[:44]:44}  -> {res[0]['payload']['author']}: "
                  f"{(res[0]['payload']['title'] or '')[:40]} | {res[0]['payload']['text'][:70]}")
    on, off = sorted(scores["ON"]), sorted(scores["OFF"])
    print(f"\nON  min {on[0]:.3f}  median {on[len(on)//2]:.3f}  max {on[-1]:.3f}")
    print(f"OFF min {off[0]:.3f}  median {off[len(off)//2]:.3f}  max {off[-1]:.3f}")
    for t in (0.50, 0.55, 0.58, 0.60, 0.62, 0.65, 0.68, 0.70):
        print(f"bar {t:.2f}: ON kept {sum(x >= t for x in on)}/{len(on)}   OFF shown {sum(x >= t for x in off)}/{len(off)}")


if __name__ == "__main__":
    main()
