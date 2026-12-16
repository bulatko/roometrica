#!/bin/sh
# Check after the restart of the server (RELEASE_BIG.md, step 3): reads only, writes nothing.
#   sh tools/release_check.sh http://127.0.0.1:<port>/ [apartment project id] [office project id]
# (1) the list of projects: none broken; the showcase (19.11, /api/showcase): its demos all present, none broken, each cover 200
# image/jpeg; (2) an apartment (default: the first showcase card, «Квартира 1» = demo-creek-beach-cad) and the office (default: the
# showcase card whose demo has «fac», demo-fac-building) open; (3) a model by its url: 200 model/gltf-binary with ETag, the same again with If-None-Match: 304; (4) the project's video: 206 on a Range;
# (5) the CLIENT the server serves understands the answer {stored: true, id} of «Открыть проект ZIP» (the modules from index.html, imports
#     followed: next to the call of /api/import/project the field `stored` is handled) — without it the release is forbidden (RELEASE_BIG.md, 0).
# Exit 0 = all well («RELEASE CHECK OK»); 1 = the server is not well; 4 = the server is well, the client does not know `stored`.
set -u
URL=${1:?usage: release_check.sh URL [apartment id] [office id]}; URL=${URL%/}
exec python3 - "$URL" "${2:-}" "${3:-}" <<'EOF'
import json,sys,urllib.request,urllib.error
url,old,fac=sys.argv[1:]
OPEN=urllib.request.build_opener(urllib.request.ProxyHandler({})).open
def get(path,headers=None):
    try:
        with OPEN(urllib.request.Request(url+path,headers=headers or {}),timeout=120) as r: return r.status,dict(r.headers),r.read()
    except urllib.error.HTTPError as e: return e.code,dict(e.headers),e.read()
bad=[]
def check(ok,msg):
    print(('ok ' if ok else 'FAIL ')+msg,flush=True)
    if not ok: bad.append(msg)
s,_,b=get('/api/projects');lst=json.loads(b)['projects'] if s==200 else []
check(s==200 and lst and not [p for p in lst if p.get('broken')],f"список проектов: {len(lst)}, сломанных {[p['id'] for p in lst if p.get('broken')]}")
s,_,b=get('/api/showcase');show=json.loads(b).get('items',[]) if s==200 else []
check(s==200 and len(show)>0 and not [x for x in show if x.get('broken')],f"витрина: {len(show)} — "+', '.join(f"{x.get('name')} ({x.get('area')} м²)" for x in show)+(f", сломанных {[x['id'] for x in show if x.get('broken')]}" if [x for x in show if x.get('broken')] else ''))
for x in show:
    s,h,b=get(f"/api/showcase/{x['slug']}/cover")
    check(s==200 and h.get('Content-Type')=='image/jpeg' and b[:3]==b'\xff\xd8\xff',f"{x['name']}: обложка {s} {h.get('Content-Type')} {len(b)} байт")
ids=[x['id'] for x in show]+[p['id'] for p in lst]
old=old or (ids[0] if ids else '')
fac=fac or next((i for i in ids if 'fac' in i),'')
for pid in [old,fac]:
    if not pid: check(False,'нет проекта для проверки');continue
    s,_,b=get('/api/projects/'+pid);p=json.loads(b).get('project') if s==200 else None
    models=[a for a in (p or {}).get('assets',[]) if a.get('url')]
    check(s==200 and p is not None,f'{pid}: открыт ({s}), предметов {len((p or {}).get("objects",[]))}, моделей по адресу {len(models)}')
    if models:
        s1,h1,b1=get(models[0]['url']);s2,_,b2=get(models[0]['url'],{'If-None-Match':h1.get('ETag','')})
        check(s1==200 and h1.get('Content-Type','').startswith('model/') and b1[:4]==b'glTF' and s2==304 and not b2,f'{pid}: модель по адресу {s1} {h1.get("Content-Type")} {len(b1)} байт, повтор {s2}')
    v=((p or {}).get('demoVideo') or {}).get('file')
    if v:
        s3,h3,_=get('/api/demo-video/'+v,{'Range':'bytes=0-1023'})
        check(s3==206,f'{pid}: видео {v}: {s3} {h3.get("Content-Range")}')
# (5) the client the server serves: the modules from index.html, their imports followed
import re
from urllib.parse import urljoin
s,_,b=get('/');todo=[urljoin(url+'/',m) for m in re.findall(r'<script[^>]*type="module"[^>]*src="([^"]+)"',b.decode('utf-8','replace'))];seen={}
while todo and len(seen)<200:
    u=todo.pop()
    if u in seen: continue
    try:
        with OPEN(u,timeout=60) as r: js=r.read().decode('utf-8','replace')
    except Exception: js=''
    seen[u]=js
    todo+=[urljoin(u,m) for m in re.findall(r'(?:\bfrom|\bimport)\s*\(?\s*[\'"](\.{1,2}/[^\'"]+?\.js)[\'"]',js)]
calls=[(u,m.start()) for u,js in seen.items() for m in re.finditer(r'/api/import/project',js)]
STORED=r'\.stored\b|\[\s*[\'"]stored[\'"]\s*\]|\{[^{}]*\bstored\b[^{}]*\}\s*='
client_ok=any(re.search(STORED,seen[u][i:i+1500]) for u,i in calls)
print(('ok ' if client_ok else 'FAIL ')+f"клиент: модулей {len(seen)}, вызовов /api/import/project {len(calls)}, обработка ответа {{stored: true, id}}: "+('есть' if client_ok else 'НЕТ — выкатывать нельзя (RELEASE_BIG.md, пункт 0)'),flush=True)
print('RELEASE CHECK OK' if not bad and client_ok else f'RELEASE CHECK FAIL: сервер {len(bad)}, клиент знает stored: {"да" if client_ok else "нет"}')
sys.exit(1 if bad else 0 if client_ok else 4)
EOF
