#!/bin/sh
# The real floor in the browser: tests/big_floor_ui.py on fac-floor-2 (and creek-beach-q for comparison), the same scenario on x4 and on
# the owner's Mac (silent stand ~/rp_oracle via ../mac_tools/mac_run.sh; never the owner's server on 8765).
#   sh tools/oracle_bigfloor.sh
# Needs: RES_IN/fac-floor-2/ (fac-floor-2.zip + fac-floor-2--<record>.webm), RES_IN/creek-beach-q.zip, HOME_RO/videos/2pPWHjMF8kU.mp4
# (creek's video), UI_PYTHON (playwright), CHROME, uv. Each project: installed as a demo into an empty data dir, the branch's server on a
# free port. Writes $RPCAM_OUT/bigfloor/{result.json, floor_*.png, creek_*.png} and a temporary directory, nothing else.
# Prints the facts; tools/check_bigfloor.sh judges result.json (no thresholds on speed). Exit 0 = result.json written.
set -u
cd "$(dirname "$0")/.." || exit 2
TMP=$(mktemp -d) || exit 2
SERVER=
trap '[ -n "$SERVER" ] && kill "$SERVER" 2>/dev/null; rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1 NODE_NO_WARNINGS=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
fail(){ echo "BIGFLOOR FAIL: $*"; exit 1; }
RES=${RES_IN:-../res_in}; DATA=${HOME_RO:-/home/jovyan/users/bulat/rp_phaseB/demo_20261110}
OUT=${RPCAM_OUT:-../wall_out}/bigfloor
UI_PY=${UI_PYTHON:-/usr/bin/python3}
TO=$(command -v timeout || command -v gtimeout || true)  # macOS has no timeout by default
SHA=$(git rev-parse HEAD 2>/dev/null || echo "${RPCAM_SHA:-?}")
FL=$RES/fac-floor-2; CZ=$RES/creek-beach-q.zip; CV=$DATA/videos/2pPWHjMF8kU.mp4
if [ $# -lt 2 ]; then
  [ -f "$FL/fac-floor-2.zip" ] || fail "нет $FL/fac-floor-2.zip"
  [ -f "$CZ" ] && [ -f "$CV" ] || fail "нет $CZ или $CV"
fi
echo "== код $SHA на $(uname -s) $(uname -m)"
UV_CACHE_DIR=${UV_CACHE_DIR:-$HOME/.cache/uv} uv venv -q --python 3.12 "$TMP/v" || fail "uv venv"
uv pip install -q --python "$TMP/v/bin/python" -r requirements.txt numpy || fail "uv pip"
PY=$TMP/v/bin/python
free_port(){ $PY -c "import socket;s=socket.socket();s.bind(('127.0.0.1',0));print(s.getsockname()[1]);s.close()"; }
serve(){  # zip video slug -> SERVER, URL
  D=$TMP/data_$3
  ROOMPLAN_DATA_DIR=$D sh tools/install_demo.sh "$1" "$2" "$3" > "$TMP/inst_$3.log" 2>&1 || { cat "$TMP/inst_$3.log"; fail "установка $3"; }
  P=$(free_port); [ "$P" != 8765 ] || P=$(free_port)
  ROOMPLAN_DATA_DIR=$D $PY server.py --port "$P" > "$TMP/s_$3.log" 2>&1 &
  SERVER=$!
  n=0; until curl -s --noproxy '*' -o /dev/null "http://127.0.0.1:$P/api/health"; do n=$((n+1)); [ $n -gt 60 ] && fail "сервер $3 не поднялся"; sleep 1; done
  URL=http://127.0.0.1:$P/
}
stop(){ kill "$SERVER" 2>/dev/null; wait "$SERVER" 2>/dev/null; SERVER=; }
if [ $# -ge 2 ]; then  # one project: <dir (absolute or under RES_IN) with one <name>.zip and its <name>--<record> videos> <slug> [out name]
  case $1 in /*) PD=$1;; *) PD=$RES/$1;; esac; SLUG=$2; NAME=${3:-$2}; O=${RPCAM_OUT:-../wall_out}/$NAME
  case $PD in *.zip) Z=$PD; PD=$(dirname "$PD");; *) Z=$(ls "$PD"/*.zip 2>/dev/null | head -1);; esac; [ -f "$Z" ] || fail "нет zip в $PD"  # a dir or one zip
  DV=$($PY -c "import json,sys,zipfile;print(json.loads(zipfile.ZipFile(sys.argv[1]).read('project.json'))['demoVideo']['file'])" "$Z")
  V=$PD/$(basename "$Z" .zip)--$DV; [ -f "$V" ] || V=$PD/$SLUG--$DV; [ -f "$V" ] || [ "$SLUG" != creek-beach-q ] || V=$DATA/videos/2pPWHjMF8kU.mp4  # the demo's video lives in HOME_RO
  echo "== $SLUG из $PD: установка, сервер ветки, Chrome"
  mkdir -p "$TMP/one"; serve "$Z" "$V" "$SLUG"
  echo "   $(grep -E '^(Записей|Видео)' "$TMP/inst_$SLUG.log" | tr '\n' ' ')"
  ${TO:+$TO 3600} $UI_PY tests/big_floor_ui.py "$URL" "$SLUG" "$TMP/one.json" "$TMP/one" 2>&1 | tail -3
  ${TO:+$TO 2400} $UI_PY tests/building_view_ui.py "$URL" "$SLUG" "$TMP/view.json" "$TMP/one" 2>&1 | tail -1  # the camera of a big project
  stop
  [ -f "$TMP/one.json" ] || fail "нет результата сценария"
  mkdir -p "$O" && rm -f "$O"/*.png "$O"/result.json "$O"/view.json && cp "$TMP"/one/*.png "$O"/ 2>/dev/null; cp "$TMP/view.json" "$O/" 2>/dev/null
  [ -f "$TMP/view.json" ] && $PY -c "
import json,sys;v=json.load(open(sys.argv[1]))
for w,X in v['windows'].items():
    print('   вид',w,{k:(x.get('worstNdc'),x.get('shareW'),x.get('shareH')) for k,x in X.items() if isinstance(x,dict) and 'worstNdc' in x},'покой',X.get('restAll'),'панорама',[(p['frameMed'],p['frameP90'],p['restAfter']['frameMed']) for p in X.get('pan',[])])
print('   ошибки вида',v['errors'])" "$TMP/view.json"
  $PY - "$TMP/one.json" "$O/result.json" "$SHA" "$(uname -s) $(uname -m)" "$PD" <<'EOF'
import json,sys
x=json.load(open(sys.argv[1]));json.dump({'sha':sys.argv[3],'host':sys.argv[4],'dir':sys.argv[5],'project':x},open(sys.argv[2],'w'),ensure_ascii=False,indent=1)
s=x.get('scene',{});q=x.get('requests',{})
print(f"   {x['slug']}: предметов {s.get('objects')}, групп {s.get('groups')}, ресурсов-моделей {s.get('modelAssets')}, готово {s.get('states')}, ошибок {s.get('assetErrorCount')}; запросов моделей {q.get('assets')} (разных {q.get('uniqueAssets')}); чужой origin {q.get('foreignCount')}; консоль {x.get('consoleCount')}, pageerror {len(x.get('pageErrors',[]))}; повтор {x.get('replay')}; ошибки {x.get('errors')}")
print(f"   этажи {x.get('levels')}; виды {x.get('views')}; смена записи {x.get('recordSwitch')}")
print(f"   числа: {json.dumps({**x.get('times',{}),**{a:b for a,b in x.get('perf',{}).items() if a!='dragMovedIds'}},ensure_ascii=False)}; GPU {x.get('gpu',{}).get('renderer')}")
EOF
  echo "ok снимки: $(cd "$O" && ls *.png 2>/dev/null | tr '\n' ' ')"
  echo "BIGFLOOR DONE"; exit 0
fi
mkdir -p "$TMP/floor" "$TMP/creek"
DV=$($PY -c "import json,sys,zipfile;print(json.loads(zipfile.ZipFile(sys.argv[1]).read('project.json'))['demoVideo']['file'])" "$FL/fac-floor-2.zip")
echo "== fac-floor-2: установка (видео записей рядом с zip), сервер ветки, Chrome"
serve "$FL/fac-floor-2.zip" "$FL/fac-floor-2--$DV" fac-floor-2
echo "   $(grep -E '^(Записей|Видео)' "$TMP/inst_fac-floor-2.log" | tr '\n' ' ')"
${TO:+$TO 2400} $UI_PY tests/big_floor_ui.py "$URL" fac-floor-2 "$TMP/floor.json" "$TMP/floor" 2>&1 | tail -3
stop
echo "== creek-beach-q (старый проект, тот же сценарий)"
serve "$CZ" "$CV" creek-beach-q
${TO:+$TO 1200} $UI_PY tests/big_floor_ui.py "$URL" creek-beach-q "$TMP/creek.json" "$TMP/creek" 2>&1 | tail -3
stop
[ -f "$TMP/floor.json" ] && [ -f "$TMP/creek.json" ] || fail "нет результата сценария"
mkdir -p "$OUT" && rm -f "$OUT"/*.png "$OUT"/result.json
for k in floor creek; do for f in "$TMP/$k"/*.png; do [ -f "$f" ] && cp "$f" "$OUT/${k}_$(basename "$f")"; done; done
$PY - "$TMP/floor.json" "$TMP/creek.json" "$OUT/result.json" "$SHA" "$(uname -s) $(uname -m)" <<'EOF'
import json,sys
fl,cr=(json.load(open(p)) for p in sys.argv[1:3])
R={'sha':sys.argv[4],'host':sys.argv[5],'floor':fl,'creek':cr}
json.dump(R,open(sys.argv[3],'w'),ensure_ascii=False,indent=1)
for k,x in [('fac-floor-2',fl),('creek-beach-q',cr)]:
    s=x.get('scene',{});q=x.get('requests',{})
    print(f"   {k}: предметов {s.get('objects')}, групп {s.get('groups')}, моделей готово {s.get('states',{}).get('ready')}, ошибок моделей {s.get('assetErrorCount')}, pending {s.get('pending')}; "
          f"запросов моделей {q.get('assets')} (разных {q.get('uniqueAssets')}) из {s.get('modelAssets')}; чужой origin {q.get('foreignCount')}; консоль {x.get('consoleCount')}, pageerror {len(x.get('pageErrors',[]))}, HTTP≥400 {len(x.get('http4xx',[]))}; "
          f"повтор акты {x.get('replay',{}).get('acts')}; видео {x.get('video',{}).get('advances')}; ошибки сценария {x.get('errors')}")
    print(f"   {k} числа: {json.dumps({**x.get('times',{}),**{a:b for a,b in x.get('perf',{}).items() if a!='dragObject'}},ensure_ascii=False)}; GPU {x.get('gpu',{}).get('renderer')}")
EOF
echo "ok снимки: $(cd "$OUT" && ls *.png | tr '\n' ' ')"
echo "BIGFLOOR DONE"
