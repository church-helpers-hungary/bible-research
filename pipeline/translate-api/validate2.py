import sqlite3, re, json, collections, random
c = sqlite3.connect('pipeline/graph/out/translations.sqlite', timeout=60)
rows = c.execute("select t.hash,t.kind,t.about,t.names,t.en,x.hu from texts t join translations x on x.hash=t.hash").fetchall()
GW = re.compile(r'[Ͱ-Ͽἀ-῿]{3,}'); HW = re.compile(r'[֐-׿]{2,}')
ENREF = re.compile(r'\b[1-3]?(?:Gen|Exo|Lev|Num|Deu|Jos|Jdg|Rut|1?Sa|2Sa|1?Ki|2Ki|1Ch|2Ch|Ezr|Neh|Est|Job|Psa|Pro|Ecc|Sng|Isa|Jer|Lam|Eze|Dan|Hos|Joe|Amo|Oba|Jon|Mic|Nah|Hab|Zep|Hag|Zec|Mal|Mat|Mar|Luk|Joh|Act|Rom|Co|Gal|Eph|Php|Col|Th|Ti|Phm|Heb|Jam|Pe|Jud|Rev)\.\d+[.:]\d+')
F = collections.defaultdict(list)
for h,k,about,names,en,hu in rows:
    if set(GW.findall(en)) - set(GW.findall(hu)): F['greek_word_lost'].append(h)
    if set(HW.findall(en)) - set(HW.findall(hu)): F['hebrew_word_lost'].append(h)
    if set(HW.findall(hu)) - set(HW.findall(en)): F['hebrew_word_new'].append(h)
    de=collections.Counter(re.findall(r'\d+',en)); dh=collections.Counter(re.findall(r'\d+',hu))
    if de!=dh:
        d=(de-dh)+(dh-de)
        if sum(d.values())>=2 or (len(en)>400 and sum(d.values())>=1): F['numbers_differ'].append(h)
    if ENREF.search(hu): F['english_ref_left'].append(h)
    if len(en)>200 and en.rstrip()[-1:] in '.)"”' and hu.rstrip()[-1:] not in '.)"””»;:!?': F['ending_cut'].append(h)
    if names:
        try: nm=json.loads(names)
        except: nm={}
        left=[e for e,v in nm.items() if len(e)>3 and re.search(r'\b'+re.escape(e)+r'\b',hu) and e.lower()!=v.lower()]
        if left: F['english_name_left'].append(h)
print({k:len(v) for k,v in F.items()})
by=collections.defaultdict(collections.Counter)
kind={r[0]:r[1] for r in rows}
for f,v in F.items():
    for h in v: by[f][kind[h]]+=1
for f in by: print(f, dict(by[f].most_common(5)))
json.dump(F,open('pipeline/translate-api/review/flags2.json','w'))
