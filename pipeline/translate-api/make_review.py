"""Builds pipeline/translate-api/review/review.html: a stratified sample of English/Hungarian pairs for a human reader."""
import sqlite3, random, html, json
random.seed(20261117)
c = sqlite3.connect('pipeline/graph/out/translations.sqlite', timeout=60)
QUOTA = {'brief':80,'headword':60,'gloss':60,'name meaning':60,'event_title':90,'summary':70,'lexdef':70,
         'tipnr':45,'easton':35,'smith':35,'isbe':35,'bdb':20}
CUT = {'tipnr':900,'easton':900,'smith':900,'isbe':900,'summary':700,'lexdef':600,'bdb':600}
rows=[]
for k,n in QUOTA.items():
    q=c.execute("select t.hash,t.kind,t.about,t.en,x.hu from texts t join translations x on x.hash=t.hash where t.kind=?",(k,)).fetchall()
    if k in CUT: q=[r for r in q if len(r[3])>40]
    rows+=random.sample(q,min(n,len(q)))
random.shuffle(rows); rows.sort(key=lambda r:list(QUOTA).index(r[1]))
out=['''<!doctype html><meta charset=utf-8><title>Fordítás ellenőrzés</title>
<style>body{font:15px/1.45 system-ui;max-width:1100px;margin:1em auto;padding:0 12px;background:#fff;color:#111}
@media(prefers-color-scheme:dark){body{background:#161616;color:#eee}textarea{background:#222;color:#eee}.c{border-color:#444}}
h2{margin-top:2em}.c{border:1px solid #ccc;border-radius:6px;padding:8px 10px;margin:8px 0}
.m{font-size:12px;color:#888}.en{color:#888;white-space:pre-wrap}.hu{white-space:pre-wrap;margin-top:4px}
textarea{width:100%;height:2.2em;margin-top:4px}label{margin-right:12px}</style>
<h1>Fordítás ellenőrzés</h1><p>@N@ szöveg. Minden elemnél: jó / hibás, és ha hibás, írd mellé a hibát. Fent az angol (szürke), alatta a magyar. A hosszú szövegek az elejükre vannak vágva. Az <b>Exportálás</b> gomb a hibás tételeket másolja a vágólapra.</p>
<button onclick=ex()>Exportálás</button>'''.replace('@N@',str(len(rows)))]
last=None
for i,(h,k,ab,en,hu) in enumerate(rows):
    if k!=last: out.append(f'<h2>{html.escape(k)}</h2>'); last=k
    cut=CUT.get(k,100000)
    e=en[:cut]+(' […]' if len(en)>cut else ''); u=hu[:int(cut*1.15)]+(' […]' if len(hu)>int(cut*1.15) else '')
    out.append(f'<div class=c id=i{i} data-h={h} data-k="{html.escape(k)}"><div class=m>#{i+1} · {html.escape(k)} · {html.escape(ab or "")} · {h[:8]}</div><div class=en>{html.escape(e)}</div><div class=hu>{html.escape(u)}</div><label><input type=radio name=r{i} value=ok> jó</label><label><input type=radio name=r{i} value=bad> hibás</label><textarea placeholder="megjegyzés"></textarea></div>')
out.append('''<script>
const K='review-state';let s={};try{s=JSON.parse(localStorage.getItem(K)||'{}')}catch(e){}
document.querySelectorAll('.c').forEach(d=>{const h=d.dataset.h,st=s[h]||{};
 if(st.r)d.querySelector('input[value='+st.r+']').checked=true;d.querySelector('textarea').value=st.n||'';
 const sv=()=>{const r=d.querySelector('input:checked');s[h]={r:r&&r.value,n:d.querySelector('textarea').value};try{localStorage.setItem(K,JSON.stringify(s))}catch(e){}};
 d.addEventListener('change',sv);d.addEventListener('input',sv)});
function ex(){const o=[];document.querySelectorAll('.c').forEach(d=>{const st=s[d.dataset.h]||{};if(st.r=='bad'||st.n)o.push(d.dataset.h+'\\t'+d.dataset.k+'\\t'+(st.r||'')+'\\t'+(st.n||'').replace(/\\s+/g,' '))});
 const t=o.join('\\n');navigator.clipboard.writeText(t).then(()=>alert(o.length+' tétel a vágólapon'),()=>prompt('Másold ki',t))}
</script>''')
open('pipeline/translate-api/review/review.html','w').write('\n'.join(out))
print(len(rows),'items')
