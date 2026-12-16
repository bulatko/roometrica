#!/bin/sh
# Oracle (reads only): the real floor opens in the browser on x4 and on the owner's Mac (silent stand), the server and the client merged.
#   sh tools/check_bigfloor.sh      (cwd: the root of the copy) -> exit 0 = green
# (0) clean tree; web/ equal to replay-20261117; tools/check_server_big.sh green on this commit (with the zip bomb)
# (1) x4: $HOME/rp_server_big/floor_runs/<HEAD>/ rc 0, out/bigfloor/result.json of HEAD: the functional facts green
# (2) Mac: /root/workspace/rp_brand/bigfloor/mac/result.json of HEAD (tools/mac_bigfloor.sh): the same facts green, numbers of speed
#     present, three shots of the floor and the log of the run there. No thresholds on speed: the numbers are for the eyes.
set -u
cd "$(dirname "$0")/.." || exit 2
fail(){ echo "CHECK FAIL: $*"; exit 1; }
BRAND=${BIGFLOOR_DIR:-/root/workspace/rp_brand/bigfloor}
[ -z "$(git status --porcelain)" ] || fail "(0) дерево не чистое"
# web/ = the client at the last merge (replay-20261117 moves on its own: «на момент последнего слияния»): the second parent of the newest
# merge of replay-20261117 into this branch, which must be in replay-20261117's history
CLIENT=$(git log --merges --format='%P' HEAD | while read -r a b; do git merge-base --is-ancestor "$b" replay-20261117 2>/dev/null && { echo "$b"; break; }; done)
[ -n "$CLIENT" ] || fail "(0) нет слияния replay-20261117"
git diff --quiet "$CLIENT" HEAD -- web || fail "(0) web/ не равен клиенту последнего слияния ${CLIENT%${CLIENT#???????}}: $(git diff --name-only "$CLIENT" HEAD -- web | head -3)"
SHA=$(git rev-parse HEAD); T=$(mktemp -d) || exit 2; trap 'rm -rf "$T"' EXIT INT TERM
sh tools/check_server_big.sh > "$T/server.log" 2>&1 || { tail -5 "$T/server.log"; fail "(0) tools/check_server_big.sh красный"; }
grep -q 'мутация bomb' "$T/server.log" || fail "(0) check_server_big.sh без проверки архива-бомбы"
echo "ok (0) дерево чистое, web/ = клиент последнего слияния (replay-20261117 ${CLIENT%${CLIENT#???????}}), check_server_big.sh зелёный ($(grep -c '^ok' "$T/server.log") пунктов, архив-бомба и её мутация)"
n=0; until ssh -o BatchMode=yes -o ConnectTimeout=20 mlspace "R=\$HOME/rp_server_big/floor_runs/$SHA; [ -f \$R/rc ] || { echo NORUN; exit 0; }; echo RC \$(cat \$R/rc); cat \$R/out/bigfloor/result.json 2>/dev/null" > "$T/x4" 2>"$T/e"; do
  n=$((n+1)); [ $n -ge 3 ] && fail "(1) x4 недоступен: $(tail -1 "$T/e")"; sleep 5
done
head -1 "$T/x4" | grep -q NORUN && fail "(1) нет прогона oracle_bigfloor.sh коммита $SHA на x4 (sh tools/x4_bigserver.sh bigfloor)"
[ "$(head -1 "$T/x4")" = "RC 0" ] || fail "(1) прогон x4: $(head -1 "$T/x4")"
tail -n +2 "$T/x4" > "$T/x4.json"
[ -f "$BRAND/mac/result.json" ] || fail "(2) нет $BRAND/mac/result.json (sh tools/mac_bigfloor.sh)"
grep -q "x4_run: commit $SHA rc 0" "$BRAND/mac.log" 2>/dev/null || fail "(2) лог $BRAND/mac.log не от прогона $SHA с rc 0"
python3 - "$T/x4.json" "$BRAND/mac/result.json" "$SHA" "$BRAND/mac" <<'EOF'
import json,os,sys
x4p,macp,SHA,macdir=sys.argv[1:]
def facts(x,name,models):
    """The functional facts of one opened project -> list of failures."""
    e=[];s=x.get('scene') or {};q=x.get('requests') or {};a=x.get('afterEdits') or {};p=x.get('perf') or {}
    if x.get('errors'): e.append(f"сценарий: {x['errors'][:2]}")
    if s.get('objects')!=models or s.get('groups')!=models: e.append(f"предметов {s.get('objects')}, групп мебели {s.get('groups')}, ожидалось {models}")
    if s.get('states',{}).get('ready')!=s.get('withAsset') or set(s.get('states',{}))-{'ready','none'}: e.append(f"модели: {s.get('states')} из {s.get('withAsset')}")
    if s.get('pending')!=0 or s.get('assetErrorCount')!=0: e.append(f"pendingAssets {s.get('pending')}, ошибок моделей {s.get('assetErrorCount')}: {s.get('assetErrors')}")
    if not (s.get('modelAssets')==s.get('modelsWithUrl')==len(s.get('modelIds',[]))) or s.get('modelsWithData'): e.append(f"моделей {s.get('modelAssets')}, с url {s.get('modelsWithUrl')}, с data {s.get('modelsWithData')}")
    if q.get('assets')!=s.get('modelAssets') or sorted(q.get('assetIds',[]))!=sorted(s.get('modelIds',[])): e.append(f"запросов моделей {q.get('assets')} (разных {q.get('uniqueAssets')}) на {s.get('modelAssets')} моделей")
    if q.get('foreignCount')!=0: e.append(f"запросы на чужой origin: {q.get('foreign')}")
    if x.get('consoleCount')!=0 or x.get('pageErrors') or x.get('http4xx'): e.append(f"ошибки: консоль {x.get('console')}, pageerror {x.get('pageErrors')}, HTTP {x.get('http4xx')}")
    r=x.get('replay') or {}
    if not r.get('started') or r.get('acts')!=[1,2,3]: e.append(f"повтор: {r}")
    if not (x.get('video') or {}).get('advances'): e.append(f"видео не играет: {x.get('video')}")
    if p.get('dragMoved') is not True or p.get('undoRestored') is not True: e.append(f"перетаскивание {p.get('dragMoved')}, отмена {p.get('undoRestored')}")
    if a.get('groups')!=models or a.get('assetErrorCount')!=0 or a.get('pending')!=0: e.append(f"после правок: {a.get('groups')} групп, ошибок {a.get('assetErrorCount')}")
    return [f'{name}: {m}' for m in e]
NUMS=['clickToProjectMs','clickToAllModelsMs','replaySec']; PERF=['frameMed','frameP90','calls','triangles','pickMed','moveMed','releaseMs','undoMs','to2dMs','to3dMs','heapMB','paramsOpenMs']
bad=[]
for tag,path in [('(1) x4',x4p),('(2) мак',macp)]:
    try: R=json.load(open(path))
    except Exception as ex: bad.append(f'{tag}: result.json не читается: {ex}');continue
    if R.get('sha')!=SHA: bad.append(f"{tag}: result.json коммита {R.get('sha')}, а HEAD {SHA}");continue
    if tag.endswith('мак') and not R.get('host','').startswith('Darwin'): bad.append(f"{tag}: прогон не на маке: {R.get('host')}")
    e=facts(R.get('floor') or {},'fac-floor-2',1158)+facts(R.get('creek') or {},'creek-beach-q',(R.get('creek') or {}).get('scene',{}).get('objects'))
    if (R.get('creek') or {}).get('scene',{}).get('modelAssets')!=20: e.append(f"creek-beach-q: моделей {(R.get('creek') or {}).get('scene',{}).get('modelAssets')}, ожидалось 20")
    if tag.endswith('мак'):
        f=R.get('floor') or {};miss=[k for k in NUMS if not isinstance((f.get('times') or {}).get(k),(int,float))]+[k for k in PERF if not isinstance((f.get('perf') or {}).get(k),(int,float))]
        if miss: e.append(f'числа скорости не сняты: {miss}')
        shots=[n for n in ['floor_3d.png','floor_plan.png','floor_camview_mid.png'] if not (os.path.isfile(os.path.join(macdir,n)) and os.path.getsize(os.path.join(macdir,n))>10000)]
        if shots: e.append(f'нет снимков: {shots}')
    if e: bad+=[f'{tag} {m}' for m in e]
    else:
        f=R['floor'];print(f"ok {tag} ({R.get('host')}, GPU {f.get('gpu',{}).get('renderer')}): fac-floor-2 1158/1158 моделей по url, ошибок 0, повтор 3 акта, видео играет; creek-beach-q 20/20")
        print(f"   числа: {json.dumps({**f.get('times',{}),**{k:f['perf'].get(k) for k in PERF}},ensure_ascii=False)}")
if bad:
    for b in bad: print('CHECK FAIL:',b[:700])
    sys.exit(1)
print('ORACLE OK')
EOF
