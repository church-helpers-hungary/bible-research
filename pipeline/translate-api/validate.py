"""Automated checks over every translation. Writes pipeline/translate-api/review/flags.json and prints a summary."""
import sqlite3, re, json, collections, unicodedata
c = sqlite3.connect('pipeline/graph/out/translations.sqlite', timeout=60)
rows = c.execute("select t.hash,t.kind,t.about,t.names,t.en,x.hu from texts t join translations x on x.hash=t.hash").fetchall()
HEB = re.compile(r'[֐-׿]'); GRK = re.compile(r'[Ͱ-Ͽἀ-῿]')
TAG = re.compile(r'<[^>]+>|\[\[[^\]]*\]\]|\{[^}]*\}')
LEAK = re.compile(r'(?i)\b(translation:|note:|here is|here\'s the|as an ai|fordítás:|megjegyzés:|\bsystem\b prompt|json)')
ENW = re.compile(r"\b(the|and|of|which|was|his|her|who|with|that|from|their)\b")
REF = re.compile(r'\b[1-3]?[A-Z][a-z]{1,3}\.\d+\.\d+')
def toks(s): return re.findall(r'\w+', s.lower())
flags = collections.defaultdict(list)
for h,k,about,names,en,hu in rows:
    f=[]
    if not hu.strip(): f.append('empty')
    if hu.strip()==en.strip() and len(en)>25: f.append('identical')
    if len(en)>40:
        r=len(hu)/len(en)
        if r<0.7: f.append('short_ratio')
        if r>1.9: f.append('long_ratio')
    if sorted(HEB.findall(en))!=sorted(HEB.findall(hu)): f.append('hebrew_changed')
    if sorted(GRK.findall(en))!=sorted(GRK.findall(hu)): f.append('greek_changed')
    if sorted(TAG.findall(en))!=sorted(TAG.findall(hu)): f.append('tags_changed')
    if LEAK.search(hu) and not LEAK.search(en): f.append('leak')
    w=toks(hu)
    if len(w)>8 and len(ENW.findall(' '.join(w)))/len(w)>0.08: f.append('english_left')
    if len(REF.findall(en))!=len(REF.findall(hu)) : f.append('refs_count')
    if re.search(r'[一-鿿Ѐ-ӿ]', hu): f.append('foreign_script')
    if re.search(r'(.{12,})\1\1', hu): f.append('repetition')
    if '�' in hu or '??' in hu and '??' not in en: f.append('garbage')
    if about and names:
        try: nm=json.loads(names)
        except: nm={}
        miss=[v for e,v in nm.items() if e in en and v and v.lower()[:max(3,len(v)-3)] not in hu.lower()]
        if len(nm) and len(miss)>=3 and len(miss)>len(nm)/2: f.append('names_unused')
    for x in f: flags[x].append(h)
tot=collections.Counter(k for _,k,*_ in rows)
print('total',len(rows)); 
for x,v in sorted(flags.items(), key=lambda a:-len(a[1])):
    kc=collections.Counter(dict(((r[0],r[1]) for r in rows))[h] for h in v)
    print(f'{x:16}{len(v):6}', dict(kc.most_common(4)))
json.dump(flags, open('pipeline/translate-api/review/flags.json','w'))
