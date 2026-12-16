#!/bin/sh
# Oracle of the release of the building-scale branch (reads only).   sh tools/check_release.sh  (cwd: the root of the copy) -> exit 0
# (0) clean tree; web/ = replay-20261117; tools/check_server_big.sh and tools/check_bigfloor.sh green on this commit
# (1) «Открыть проект ZIP» of the floor's exported ZIP (both builds: models of 28 MB and of 272 MB): stored as a local project, listed,
#     every model by url, sha256 of 30 equal, source.zip = the ZIP; the zip bomb still 400 (tests/test_big_server.py)
# (2) the save of fac-floor-2 with one object moved ≤ 3 s on x4 (both builds), every model's sha256 the same, source.zip unchanged
# (4) the client served by this commit handles {stored: true, id} of «Открыть проект ZIP» (release_check.sh in the rehearsal, rc 0)
# (5) the import loss end to end in Chrome on x4 (tools/oracle_bigimport.sh): green on this commit, red on the client of 4342566
# (6) the accepted builds b5facac (shared models): fac-floor-2 1158/710, fac-building 2355/1417 — import, save, export → import;
#     the building installed as a demo with its 28 videos, each served 200/206
# (3) the rehearsal of the release on x4 ($HOME/rp_server_big/release_runs/<HEAD>/result.json): old server -> this -> old (rollback):
#     which projects open at each step; everything opens, except what the old server never could (reported by name)
set -u
cd "$(dirname "$0")/.." || exit 2
fail(){ echo "CHECK FAIL: $*"; exit 1; }
[ -z "$(git status --porcelain)" ] || fail "(0) дерево не чистое"
# web/ = the client at the last merge (replay-20261117 moves on its own: «на момент последнего слияния»): the second parent of the newest
# merge of replay-20261117 into this branch, which must be in replay-20261117's history
CLIENT=$(git log --merges --format='%P' HEAD | while read -r a b; do git merge-base --is-ancestor "$b" replay-20261117 2>/dev/null && { echo "$b"; break; }; done)
[ -n "$CLIENT" ] || fail "(0) нет слияния replay-20261117"
git diff --quiet "$CLIENT" HEAD -- web || fail "(0) web/ не равен клиенту последнего слияния"
echo "   клиент последнего слияния: $(git log -1 --format='%h %cd' --date=format:%H:%M "$CLIENT"); вершина replay-20261117 впереди на $(git rev-list --count "$CLIENT"..replay-20261117)"
SHA=$(git rev-parse HEAD); T=$(mktemp -d) || exit 2; trap 'rm -rf "$T"' EXIT INT TERM
sh tools/check_bigfloor.sh > "$T/bf.log" 2>&1 || { tail -6 "$T/bf.log"; fail "(0) tools/check_bigfloor.sh красный (в нём check_server_big.sh)"; }
echo "ok (0) дерево чистое, web/ = клиент последнего слияния, check_server_big.sh и check_bigfloor.sh зелёные"
n=0; until ssh -o BatchMode=yes -o ConnectTimeout=20 mlspace "B=\$HOME/rp_server_big; cat \$B/runs/$SHA/result.json; echo; echo '#####'; cat \$B/release_runs/$SHA/rc 2>/dev/null; echo '#####'; cat \$B/release_runs/$SHA/result.json 2>/dev/null; echo '#####'; cat \$B/import_runs/$SHA/rc 2>/dev/null; echo '#####'; cat \$B/import_runs/$SHA/out/result.json 2>/dev/null" > "$T/x4" 2>"$T/e"; do
  n=$((n+1)); [ $n -ge 3 ] && fail "x4 недоступен: $(tail -1 "$T/e")"; sleep 5
done
python3 - "$T/x4" "$SHA" <<'EOF'
import json,sys
parts=open(sys.argv[1]).read().split('#####');SHA=sys.argv[2]
R=json.loads(parts[0]);rc=parts[1].strip();REL=json.loads(parts[2]) if parts[2].strip() else None
irc=parts[3].strip() if len(parts)>3 else '';IMP=json.loads(parts[4]) if len(parts)>4 and parts[4].strip() else None
def import_facts(x):
    """The import loss: A open -> «Открыть проект ZIP» -> a new B shown, saved into B; A byte for byte. -> failures"""
    if not x: return ['нет прогона']
    e=[]
    if x.get('errors') or x.get('pageErrors'): e.append(f"ошибки {x.get('errors')} {x.get('pageErrors')}")
    if not x.get('B') or x.get('B')==x.get('A') or len(x.get('newProjects') or [])!=1: e.append(f"новый проект B: {x.get('newProjects')}")
    if x.get('pageQueryAfter')!=x.get('B') or x.get('pageQuery')!=x.get('B'): e.append(f"страница показывает ?project={x.get('pageQuery')}/{x.get('pageQueryAfter')}, а B={x.get('B')}")
    if x.get('shaA0')!=x.get('shaA1') or not x.get('shaA0'): e.append('проект A изменился — потеря A')
    if not x.get('shaB1') or x.get('shaB1')==x.get('shaB0') or x.get('savedCeilingB')!=3.1: e.append(f"сохранение не дошло до B: потолок {x.get('savedCeilingB')}")
    if x.get('sourceB')!=x.get('zipSha'): e.append('source.zip B не равен загруженному ZIP')
    if x.get('shownModels')!=1158: e.append(f"моделей по адресу на странице {x.get('shownModels')}")
    return e
bad=[]
def same(pairs,n): return len(pairs)==n and len({p[0] for p in pairs})==n and all(p[1] and p[1]==p[2] for p in pairs)
# (1) the stored import, (2) the save — on both builds of the floor
for tag,F in [('fac-floor-2',R.get('floor') or {}),('fac-floor-2 большой (272 МБ GLB)',R.get('floorBig') or {})]:
    n=(F.get('floor') or {}).get('modelsInZip');x=F.get('export') or {};ir=x.get('importRoute') or {};s=F.get('save') or {};r=F.get('reread') or {}
    if not F: bad.append(f'{tag}: нет прогона');continue
    e1=[]
    if not (ir.get('status')==200 and ir.get('stored') is True and ir.get('id')): e1.append(f"импорт не сохранён: {ir.get('status')} {ir.get('error')}")
    elif not (ir.get('listedLocal') and ir.get('models')==ir.get('withUrl')==n and ir.get('withData')==0 and same(ir.get('pairs',[]),30) and ir.get('sourceSameAsZip')):
        e1.append(f"импорт: в списке {ir.get('listedLocal')}, моделей {ir.get('models')} по адресу {ir.get('withUrl')} из {n}, data {ir.get('withData')}, sha 30 {same(ir.get('pairs',[]),30)}, source=ZIP {ir.get('sourceSameAsZip')}")
    if e1: bad+=[f'(1) {tag}: {m}' for m in e1]
    else: print(f"ok (1) {tag}: «Открыть проект ZIP» → локальный проект {ir['id']} в списке, {n}/{n} моделей по адресу, sha256 30/30, source.zip = ZIP; {ir.get('sec')} с, ответ {ir.get('answerBytes')} байт")
    am=r.get('allModels') or {}
    e2=[]
    if s.get('status')!=200 or not isinstance(s.get('sec'),(int,float)) or s['sec']>3: e2.append(f"сохранение {s.get('status')} за {s.get('sec')} с (порог 3 с)")
    if not (am.get('same') is True and am.get('count')==n): e2.append(f'модели после сохранения: {am}')
    if r.get('sourceSha')!=(F.get('floor') or {}).get('sha256'): e2.append('source.zip изменился')
    if e2: bad+=[f'(2) {tag}: {m}' for m in e2]
    else: print(f"ok (2) {tag}: сохранение с одним сдвинутым предметом {s['sec']} с ≤ 3 с, sha256 всех {n} моделей прежние, source.zip побайтно прежний; экспорт ZIP {x.get('sec')} с")
# (6) the accepted builds of stage 4 (run b5facac): models SHARED by objects — resources counted apart from objects
EXP={'shared_floor2':('fac-floor-2',1158,710),'shared_building':('fac-building',2355,1417)}
FLS=R.get('floors') or {}
for key,(name,no,nr) in EXP.items():
    F=FLS.get(key) or {};e=[]
    if not F: bad.append(f'(6) b5facac {name}: нет прогона');continue
    if F.get('error'): e.append('драйвер: '+F['error'][-200:])
    sh0=(F.get('floor') or {}).get('shape') or {};o=F.get('open') or {};d=F.get('download') or {};s=F.get('save') or {};r=F.get('reread') or {};x=F.get('export') or {};ir=x.get('importRoute') or {}
    if (sh0.get('objects'),sh0.get('resources'))!=(no,nr) or sh0.get('missingRefs'): e.append(f"архив: предметов {sh0.get('objects')}, ресурсов {sh0.get('resources')}, ожидалось {no}/{nr}; без ресурса {sh0.get('missingRefs')}")
    if o.get('status')!=200 or o.get('objects')!=no or not (o.get('models')==o.get('withUrl')==nr) or o.get('withData') or o.get('refsMissing'): e.append(f"открытие: {o.get('status')}, предметов {o.get('objects')}, ресурсов {o.get('models')} по адресу {o.get('withUrl')}, без ресурса {o.get('refsMissing')}")
    if not same(d.get('pairs',[]),30): e.append('sha256 30 ресурсов по адресу не сошлись')
    am=r.get('allModels') or {};rs=r.get('shape') or {}
    if s.get('status')!=200 or not isinstance(s.get('sec'),(int,float)) or s['sec']>3: e.append(f"сохранение {s.get('status')} за {s.get('sec')} с")
    if not (am.get('same') is True and am.get('count')==nr): e.append(f'ресурсы после сохранения: {am}')
    if (rs.get('objects'),rs.get('resources'),rs.get('assetEntries'))!=(no,nr,sh0.get('assetEntries')) or rs.get('missingRefs'): e.append(f"после сохранения: предметов {rs.get('objects')}, ресурсов {rs.get('resources')}, записей assets/ {rs.get('assetEntries')} (было {sh0.get('assetEntries')}), без ресурса {rs.get('missingRefs')}")
    if r.get('sourceSha')!=(F.get('floor') or {}).get('sha256'): e.append('source.zip изменился')
    xs=x.get('shape') or {}
    if x.get('status')!=200 or (xs.get('objects'),xs.get('resources'),xs.get('assetEntries'))!=(no,nr,sh0.get('assetEntries')) or xs.get('missingRefs') or not same(x.get('pairs',[]),30): e.append(f"экспорт: {x.get('status')}, {xs}")
    iss=ir.get('shape') or {}
    if not (ir.get('stored') is True and ir.get('listedLocal') and ir.get('models')==ir.get('withUrl')==nr and ir.get('objects')==no and not ir.get('refsMissing') and iss.get('assetEntries')==sh0.get('assetEntries') and same(ir.get('pairs',[]),30)):
        e.append(f"экспорт → импорт: stored {ir.get('stored')}, в списке {ir.get('listedLocal')}, ресурсов {ir.get('models')} по адресу {ir.get('withUrl')}, предметов {ir.get('objects')}, записей {iss.get('assetEntries')}, без ресурса {ir.get('refsMissing')}")
    if name=='fac-building':
        v=F.get('videos') or {};ins=F.get('install') or {}
        bad_v=[c for c in v.get('checked',[]) if c[1] not in (200,206)]
        if v.get('recordings')!=28 or len(v.get('checked',[]))!=28 or bad_v or not set(ins.get('recordings',[]))<=set(ins.get('videos',[])) or ins.get('rc')!=0:
            e.append(f"установка здания: rc {ins.get('rc')}, записей {v.get('recordings')}, проверено видео {len(v.get('checked',[]))}, не 200/206 {bad_v[:3]}")
    if e: bad+=[f'(6) b5facac {name}: {m}' for m in e]
    else:
        print(f"ok (6) b5facac {name}: предметов {no} / ресурсов {nr} (общих {sh0.get('sharedResources')}), все по адресу, sha256 30/30; сохранение {s['sec']} с, все {nr} ресурсов прежние, записей assets/ {sh0.get('assetEntries')} = {rs.get('assetEntries')}; экспорт {x.get('sec')} с → импорт {ir.get('sec')} с: {ir.get('objects')} / {ir.get('models')}, записей {iss.get('assetEntries')}")
        if name=='fac-building':
            v=F['videos'];c={}
            for _,st in v['checked']: c[st]=c.get(st,0)+1
            print(f"ok (6) установка здания демо (tools/install_demo.sh): {v['recordings']} записей, видео всех 28 по /api/demo-video/…: {c}")
# the mutation «a save that loses the shared resources» (oracle_bigserver.sh): red only by its own sign — the save answered 200 and the
# saved file has fewer resources than the source (objects left without theirs); anything else is not a proof
MS=(R.get('mutations') or {}).get('shared') or {}
if not MS: bad.append('(6) мутация «сохранение теряет общие ресурсы»: нет прогона')
else:
    sv=MS.get('save') or {};ss=sv.get('shape') or {};src=(MS.get('floor') or {}).get('shape') or {}
    if sv.get('status')==200 and ss and src and ss.get('resources',0)<src.get('resources',0) and ss.get('missingRefs'):
        print(f"ok (6) мутация «сохранение теряет общие ресурсы» → красный по своему признаку: ресурсов {src.get('resources')} → {ss.get('resources')}, предметы без ресурса {ss.get('missingRefs')[:2]}…; повторное чтение: {(MS.get('error') or 'ошибки нет').strip().splitlines()[-1][:90]}")
    else: bad.append(f"(6) мутация «сохранение теряет общие ресурсы» не дошла до своего признака: сохранение {sv.get('status')}, ресурсов {src.get('resources')} → {ss.get('resources')}")
big=R.get('big') or {};names=' '.join(big.get('failedNames') or [])
if big.get('failed')!=0 or big.get('passed',0)<10: bad.append(f'(1) тесты tests/test_big_server.py: {big}')
else: print(f"ok (1) архив-бомба 400, импорт с моделями сохраняется, без моделей — как раньше (tests/test_big_server.py: {big['passed']} passed)")
# (3) the rehearsal
if rc!='0' or not REL: bad.append(f'(3) нет репетиции выкатки коммита {SHA} (sh tools/x4_bigserver.sh release), rc {rc!r}')
elif REL.get('sha')!=SHA or REL.get('error'): bad.append(f"(3) репетиция: sha {REL.get('sha')}, ошибка {str(REL.get('error'))[-300:]}")
else:
    st=REL['steps'];fl=REL.get('floorImportId');e=[]
    if any(v['rc'] for v in REL['install'].values()): e.append(f"установка старым установщиком: {REL['install']}")
    for name,S in st.items():
        for ph in ['survey','after']:
            v=S.get(ph) or {};ids=v.get('_list',{}).get('ids',[])
            if v.get('_list',{}).get('status')!=200 or v.get('_list',{}).get('broken'): e.append(f"{name}/{ph}: список {v.get('_list')}")
            for pid in ids:
                if pid==fl and name.startswith('S3'): continue
                p=v.get(pid) or {}
                if p.get('status')!=200 or p.get('same') is not True: e.append(f"{name}/{ph}: {pid} {p.get('status')} {p.get('error','')} same={p.get('same')}")
        for pid,sv in (S.get('saved') or {}).items():
            if pid!=fl and sv.get('status')!=200: e.append(f"{name}: сохранение {pid}: {sv}")
    s2=st.get('S2 new') or {}
    rcheck=s2.get('releaseCheck') or {}
    if rcheck.get('rc') not in (0,4): e.append(f"release_check.sh после перезапуска (сервер): {rcheck.get('out','')[-300:]}")
    if not ((s2.get('importFloor') or {}).get('stored') and fl): e.append(f"импорт этажа на новом сервере: {s2.get('importFloor')}")
    if e: bad+=[f'(3) {m}' for m in e]
    else:
        print(f"ok (3) репетиция выкатки на x4: старый 0c74d63 → новый {SHA[:7]} → откат на старый")
        for name,S in st.items():
            v=S['after'];print(f"   {name}: " + ', '.join(f"{pid} {v[pid]['status']}" + (f" ({v[pid].get('objects')} предм., по адресу {v[pid].get('byUrl')})" if v[pid]['status']==200 else f" — {v[pid].get('error','')[:90]}") for pid in v['_list']['ids']))
        s3=st['S3 rollback']['after'].get(fl) or {}
        print(f"   после отката этаж, импортированный новым сервером ({fl}): {s3.get('status')} {s3.get('error','')[:120]} — в списке, данные целы, откроется снова после возврата на новый сервер")
    # (4) the client understands {stored: true, id}: the gate of release_check.sh (rc 0; 4 = the server well, the client not)
    cl=[l for l in rcheck.get('out','').splitlines() if 'клиент:' in l]
    if rcheck.get('rc')!=0: bad.append(f"(4) клиент не понимает ответ импорта {{stored: true, id}} — выкатывать нельзя (RELEASE_BIG.md, пункт 0): {cl[-1] if cl else rcheck.get('out','')[-200:]}")
    else: print(f"ok (4) {cl[-1] if cl else 'release_check.sh: клиент знает stored'}")
# (5) the import loss end to end in Chrome on x4, and its mutation (the client before 98a4d0f)
if irc!='0' or not IMP or IMP.get('sha')!=SHA: bad.append(f'(5) нет сквозной проверки импорта коммита {SHA} (sh tools/x4_bigserver.sh import), rc {irc!r}')
else:
    e=import_facts(IMP.get('now'));m=import_facts(IMP.get('mutation'))
    if e: bad.append('(5) импорт в браузере: '+'; '.join(e))
    else:
        x=IMP['now'];print(f"ok (5) Chrome x4: открыта копия A={x['A']} → «Открыть проект ZIP» этажа → новый B={x['B']} (?project={x['pageQueryAfter']}, {x['shownModels']} моделей по адресу) → правка и «Сохранить» → изменился B (потолок {x['savedCeilingB']}), A побайтно прежний")
    # the mutation counts as red ONLY by its own sign: the scenario reached the save, B was created, the page stayed on ?project=A and
    # A's file changed (the loss). Anything else (a timeout, no facts file, no B) is not a proof: the mutation did not reach the save.
    mx=IMP.get('mutation') or {}
    lost=bool(mx) and not mx.get('errors') and len(mx.get('newProjects') or [])==1 and mx.get('pageQueryAfter')==mx.get('A') and bool(mx.get('shaA0')) and bool(mx.get('shaA1')) and mx.get('shaA0')!=mx.get('shaA1')
    if lost: print(f"ok (5) мутация web/ 4342566 (без обработки stored) → красный по своему признаку: страница осталась на ?project={mx['A']}, файл A изменился (sha {mx['shaA0'][:8]} → {mx['shaA1'][:8]}), импорт создал B={mx['B']}")
    elif not m: bad.append('(5) мутация web/ 4342566 осталась зелёной: потери A нет')
    else: bad.append(f"(5) мутация web/ 4342566 не дошла до сохранения — не доказательство: ошибки {mx.get('errors') or '—'}, новых проектов {mx.get('newProjects')}, страница ?project={mx.get('pageQueryAfter')}, A {'изменён' if mx.get('shaA0')!=mx.get('shaA1') else 'прежний'}" if mx else '(5) мутация web/ 4342566 не дошла до сохранения: нет файла фактов import_mutation.json')
if bad:
    for b in bad: print('CHECK FAIL:',b[:700])
    sys.exit(1)
print('ORACLE OK')
EOF
