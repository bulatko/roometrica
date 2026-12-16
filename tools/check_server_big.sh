#!/bin/sh
# Oracle of the building-scale server (reads only): the x4 run of THIS commit (tools/x4_bigserver.sh) and its raw numbers.
#   sh tools/check_server_big.sh      (cwd: the root of the copy) -> exit 0 = green
# (0) clean tree, web/ unchanged against replay-20261117; (1) $HOME/rp_server_big/runs/<HEAD>/ rc 0 + result.json;
# (2) base server tests (2) ... (7) and three mutations: every verdict recomputed here from raw numbers, not from flags.
set -u
cd "$(dirname "$0")/.." || exit 2
fail(){ echo "CHECK FAIL: $*"; exit 1; }
[ -z "$(git status --porcelain)" ] || fail "(0) дерево не чистое"
git rev-parse --verify -q replay-20261117 >/dev/null || fail "(0) нет ветки replay-20261117"
[ -z "$(git diff --name-only replay-20261117...HEAD -- web)" ] || fail "(0) web/ изменён: $(git diff --name-only replay-20261117...HEAD -- web | head -3)"
echo "ok (0) дерево чистое, web/ не тронут"
SHA=$(git rev-parse HEAD); T=$(mktemp -d) || exit 2; trap 'rm -rf "$T"' EXIT INT TERM
n=0; until ssh -o BatchMode=yes -o ConnectTimeout=20 mlspace "R=\$HOME/rp_server_big/runs/$SHA; [ -f \$R/rc ] || { echo NORUN; exit 0; }; echo RC \$(cat \$R/rc); [ -f \$R/result.json ] && cat \$R/result.json" > "$T/r" 2>"$T/e"; do
  n=$((n+1)); [ $n -ge 3 ] && fail "(1) x4 недоступен: $(tail -1 "$T/e")"; sleep 5
done
head -1 "$T/r" | grep -q NORUN && fail "(1) нет прогона коммита $SHA на x4 (sh tools/x4_bigserver.sh)"
[ "$(head -1 "$T/r")" = "RC 0" ] || fail "(1) прогон $SHA: $(head -1 "$T/r")"
tail -n +2 "$T/r" > "$T/result.json"; [ -s "$T/result.json" ] || fail "(1) нет result.json"
python3 - "$T/result.json" "$SHA" <<'EOF'
import json,sys
R=json.load(open(sys.argv[1]));SHA=sys.argv[2]
MB=1024*1024;BASE_PASSED=83  # 0c74d63 on x4: 83 passed, 1 failed (a web/ test, deselected in oracle_bigserver.sh)
def same(pairs,n): return len(pairs)==n and len({p[0] for p in pairs})==n and all(p[1] and p[1]==p[2] for p in pairs)
def s3(F):
    e=[];o=F.get('open',{});d=F.get('download',{});fl=F.get('floor',{});n=fl.get('modelsInZip')
    if F.get('install',{}).get('rc')!=0: e.append(f"установка rc {F.get('install',{}).get('rc')}")
    if not set(F.get('install',{}).get('recordings',[]))<=set(F.get('install',{}).get('videos',[])) or not F.get('install',{}).get('recordings'): e.append('видео записей не все установлены')
    if n!=1158: e.append(f'моделей в zip {n}, ожидалось 1158')
    if o.get('status')!=200: e.append(f"открытие {o.get('status')}")
    if not (o.get('jsonBytes') or 1e18)<12*MB: e.append(f"JSON {o.get('jsonBytes')} байт ≥ 12 МБ")
    if not (o.get('models')==o.get('withUrl')==n): e.append(f"моделей с url {o.get('withUrl')} из {o.get('models')}, в zip {n}")
    if o.get('withData')!=0: e.append(f"у моделей data: {o.get('withData')}")
    dr=o.get('demoRoute',{})
    if dr.get('status')!=200 or dr.get('withUrl')!=n or dr.get('withData')!=0 or not (dr.get('jsonBytes') or 1e18)<12*MB: e.append(f'/api/demo-project: {dr}')
    if not same(d.get('pairs',[]),30): e.append('sha256 30 моделей по url не сошлись')
    if any(p[3]!='model/gltf-binary' for p in d.get('pairs',[])): e.append('Content-Type не model/gltf-binary')
    if d.get('status304')!=304 or d.get('body304')!=0 or not d.get('etag'): e.append(f"повтор: {d.get('status304')}, тело {d.get('body304')}")
    if d.get('contentLength')!=d.get('bodyLength'): e.append('Content-Length не равен телу')
    if not (o.get('peakMB') or 1e9)<600: e.append(f"пик памяти {o.get('peakMB')} МБ ≥ 600")
    if not isinstance(o.get('sec'),(int,float)): e.append('нет времени ответа')
    return e
def s4(F):
    e=[];s=F.get('save',{});r=F.get('reread');n=F.get('floor',{}).get('modelsInZip')
    if s.get('status')!=200: return [f"сохранение {s.get('status')}"]
    if not s.get('requestBytes',1e18)<12*MB: e.append(f"тело {s.get('requestBytes')} ≥ 12 МБ")
    if s.get('dataInRequest')!=0: e.append('в запросе есть data')
    if s.get('ghost',{}).get('status')!=400 or 'ghost.glb' not in s.get('ghost',{}).get('error',''): e.append(f"призрак: {s.get('ghost')}")
    if not r: return e+['нет повторного чтения']
    if r.get('status')!=200 or r.get('models')!=n or r.get('withData')!=0: e.append(f"чтение: {r.get('status')}, моделей {r.get('models')}")
    mx=r.get('movedX',[0,1])
    if mx[0]!=mx[1] or mx[0]==r.get('movedXBefore'): e.append(f'предмет не сдвинут: {mx} было {r.get("movedXBefore")}')
    if not same(r.get('pairs',[]),30): e.append('sha256 30 моделей после сохранения не сошлись')
    if r.get('sourceSha')!=F.get('floor',{}).get('sha256'): e.append('source.zip не равен архиву демо')
    if r.get('sameExceptUrls') is not True: e.append('проект после сохранения-чтения отличается (кроме url)')
    return e
def s5(F):
    e=[];o=F.get('old',{});r=o.get('reread') or {};f=F.get('reread') or {}
    if o.get('install',{}).get('rc')!=0 or o.get('status')!=200: e.append(f"creek-beach-q: установка {o.get('install',{}).get('rc')}, открытие {o.get('status')}")
    if not (o.get('modelsInZip',0)>0 and o.get('models')==o.get('withUrl')==o.get('modelsInZip')): e.append('у creek-beach-q не все модели по url')
    if not same(o.get('pairs',[]),o.get('modelsInZip',-1)) or not same(r.get('pairs',[]),o.get('modelsInZip',-1)): e.append('модели creek-beach-q не те же до/после сохранения')
    if not o.get('otherData') or not same(o.get('otherData',[]),len(o.get('otherData',[]))) or not same(r.get('otherData',[]),len(o.get('otherData',[]))): e.append('прочие ресурсы creek-beach-q не с data или изменились')
    if o.get('saveStatus')!=200 or r.get('status')!=200 or r.get('sameExceptUrls') is not True: e.append(f"сохранение-чтение creek-beach-q: {o.get('saveStatus')} {r.get('status')} {r.get('sameExceptUrls')}")
    for k in ['levels','recordings','keepHeight','patch']:
        v=f.get(k,[0,0,False,0])
        if not (v[3]>0 and v[0]==v[1]==v[3] and v[2] is True): e.append(f'поле {k} не сохранено: {v}')
    return e
def s6(F):
    l=F.get('limits',{});e=[]
    want={'-0.25':200,'-0.35':400,'assets 5000':200,'assets 5001':400,'foreignUrlOnly':400,'ghostArchiveOpen':400}
    e+=[f'{k}: {l.get(k)}, ожидалось {v}' for k,v in want.items() if l.get(k)!=v]
    if not l.get('ghostArchiveInstall'): e.append('архив-призрак установлен')
    fu=l.get('foreignUrl',{})
    if fu.get('create')!=200 or fu.get('url')!=fu.get('expect') or not str(fu.get('url')).startswith('/api/'): e.append(f'чужой url: {fu}')
    return e
def s7(F):
    x=F.get('export');n=F.get('floor',{}).get('modelsInZip')
    if not x: return ['экспорт не выполнен']
    e=[]
    if x.get('validateStatus')!=200 or x.get('validateWithData')!=0: e.append(f"/api/validate {x.get('validateStatus')}")
    if x.get('status')!=200: return e+[f"экспорт {x.get('status')}"]
    if x.get('models')!=n: e.append(f"моделей в ZIP {x.get('models')} из {n}")
    if not same(x.get('pairs',[]),30): e.append('sha256 30 моделей в ZIP не сошлись')
    ro=x.get('reopen',{})
    if not ro.get('ok') or ro.get('models')!=n: e.append(f'ZIP не открывается заново: {ro}')
    ir=x.get('importRoute') or {}
    if ir.get('status') not in (200,400): e.append(f'/api/import/project на ZIP этажа: {ir}')  # 400 above 250 MB inlined is the zip-bomb limit, reported
    if x.get('ghost /api/validate')!=400 or x.get('ghost /api/export/project')!=400: e.append('призрак в validate/export не 400')
    return e
bad=[]
if R.get('sha')!=SHA: bad.append(f"(1) result.json другого коммита {R.get('sha')}")
b=R.get('base') or {};g=R.get('big') or {}
if not (b.get('failed')==0 and b.get('passed',0)>=BASE_PASSED): bad.append(f"(2) база: passed {b.get('passed')} (планка {BASE_PASSED}), failed {b.get('failed')} {b.get('failedNames')}")
else: print(f"ok (2) база: passed {b['passed']} ≥ {BASE_PASSED}, failed 0, skipped {b.get('skipped')}")
if not (g.get('failed')==0 and g.get('passed',0)>=5): bad.append(f"(2) новые тесты: {g}")
if g.get('failed')==0 and g.get('passed',0)>=5:
    print(f"ok (2) новые тесты: passed {g.get('passed')} (в том числе архив-бомба: отказ до разворачивания, память сервера < 300 МБ)")
bm=R.get('bombMutation') or {}
if not any(n.endswith('test_zip_bomb_import') for n in bm.get('failedNames') or []): bad.append(f"мутация bomb (общий предел 2 ГБ): тест архива-бомбы не красный: {bm}")
else: print('ok мутация bomb (общий предел 2 ГБ) → тест архива-бомбы красный')
W=R.get('warnings') or {};wp=W.get('prev') or {};wn=W.get('now') or {}
if not (wp.get('creek') and wn.get('creek') and wp['creek']['ceiling']==wn['creek']['ceiling'] and wp['creek']['all']==wn['creek']['all']): bad.append(f"предупреждения creek-beach-q до/после не совпали: {wp.get('creek')} / {wn.get('creek')}")
elif not (wp.get('floor') and wn.get('floor') and wn['floor']['count']<wp['floor']['count']): bad.append(f"«выше потолка» на fac-floor-2 не уменьшились: {wp.get('floor',{}).get('count')} → {wn.get('floor',{}).get('count')}")
else: print(f"ok предупреждения «выше потолка»: fac-floor-2 {wp['floor']['count']} → {wn['floor']['count']}; creek-beach-q {wp['creek']['count']} = {wn['creek']['count']} (список тот же)")
F=R.get('floor') or {}
if F.get('error'): bad.append('драйвер упал: '+F['error'][-300:])
for name,fn in [('(3)',s3),('(4)',s4),('(5)',s5),('(6)',s6),('(7)',s7)]:
    e=fn(F)
    if e: bad.append(f'{name} '+'; '.join(e))
    else: print(f'ok {name}')
o=F.get('open',{})
print(f"   «Открыть проект ZIP» этажа (/api/import/project): {(F.get('export') or {}).get('importRoute')}")
print(f"   числа (3): JSON {o.get('jsonBytes')} байт, {o.get('sec')} с, пик {o.get('peakMB')} МБ; сохранение {F.get('save',{}).get('requestBytes')} байт {F.get('save',{}).get('sec')} с; вход {R.get('input')}")
for m,sec in [('inline',s3),('save',s4),('export',s7)]:
    M=(R.get('mutations') or {}).get(m)
    if not M: bad.append(f'мутация {m}: нет прогона');continue
    e=sec(M)
    if not e: bad.append(f'мутация {m}: раздел остался зелёным')
    else: print(f"ok мутация {m} → красный: {e[0][:120]}")
if bad:
    for x in bad: print('CHECK FAIL:',x[:600])
    sys.exit(1)
print('ORACLE OK')
EOF
