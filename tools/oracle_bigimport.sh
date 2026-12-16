#!/bin/sh
# The import loss of the review of 7f16f7d end to end in Chrome (tests/big_import_ui.py), on this commit and on the mutation «the client
# without the handling of stored» (web/ of 4342566, before 98a4d0f). For each: creek-beach-q and fac-floor-2 installed as demos into an empty
# data dir, a saved copy A of creek-beach-q (POST save), the floor exported as ZIP (/api/export/project), the page on A, «Открыть проект ZIP».
#   sh tools/oracle_bigimport.sh <out dir>      env as oracle_bigfloor.sh: RES_IN (fac-floor-2/, creek-beach-q.zip), HOME_RO, UI_PYTHON, CHROME
# Writes <out dir>/result.json {sha, now, mutation}; tools/check_release.sh (5) judges. Exit 0 = result written.
set -u
cd "$(dirname "$0")/.." || exit 2
OUT=$1; mkdir -p "$OUT" || exit 2
TMP=$(mktemp -d) || exit 2; SERVER=
trap '[ -n "$SERVER" ] && kill "$SERVER" 2>/dev/null; rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
fail(){ echo "BIGIMPORT FAIL: $*"; exit 1; }
RES=${RES_IN:-../res_in}; DATA=${HOME_RO:-/home/jovyan/users/bulat/rp_phaseB/demo_20261110}; UI_PY=${UI_PYTHON:-/usr/bin/python3}
FL=$RES/fac-floor-2; CZ=$RES/creek-beach-q.zip; CV=$DATA/videos/2pPWHjMF8kU.mp4
SHA=$(git rev-parse HEAD 2>/dev/null || echo "${RPCAM_SHA:-?}"); MUT=4342566
UV_CACHE_DIR=${UV_CACHE_DIR:-$HOME/.cache/uv} uv venv -q --python 3.12 "$TMP/v" || fail "uv venv"
uv pip install -q --python "$TMP/v/bin/python" -r requirements.txt numpy || fail "uv pip"
PY=$TMP/v/bin/python
DV=$($PY -c "import json,sys,zipfile;print(json.loads(zipfile.ZipFile(sys.argv[1]).read('project.json'))['demoVideo']['file'])" "$FL/fac-floor-2.zip")
run(){  # app dir, tag
  D=$TMP/data_$2; mkdir -p "$TMP/shots_$2"
  (cd "$1" && ROOMPLAN_DATA_DIR=$D sh tools/install_demo.sh "$CZ" "$CV" creek-beach-q --default && ROOMPLAN_DATA_DIR=$D sh tools/install_demo.sh "$FL/fac-floor-2.zip" "$FL/fac-floor-2--$DV" fac-floor-2) > "$TMP/inst_$2.log" 2>&1 || { cat "$TMP/inst_$2.log"; fail "установка $2"; }
  P=$($PY -c "import socket;s=socket.socket();s.bind(('127.0.0.1',0));print(s.getsockname()[1]);s.close()")
  (cd "$1" && ROOMPLAN_DATA_DIR=$D exec $PY server.py --port "$P") > "$TMP/s_$2.log" 2>&1 &
  SERVER=$!
  n=0; until curl -s --noproxy '*' -o /dev/null "http://127.0.0.1:$P/api/health"; do n=$((n+1)); [ $n -gt 60 ] && fail "сервер $2 не поднялся"; sleep 1; done
  # A: a saved copy of creek-beach-q; the floor's ZIP exported by the server
  A=$($PY - "http://127.0.0.1:$P" "$TMP/floor_$2.zip" <<'EOF'
import json,sys,urllib.request
u,zp=sys.argv[1:];O=urllib.request.build_opener(urllib.request.ProxyHandler({})).open
def call(p,body=None):
    r=urllib.request.Request(u+p,data=None if body is None else json.dumps(body).encode(),headers={'Content-Type':'application/json'})
    with O(r,timeout=600) as x: return x.read()
p=json.loads(call('/api/projects/demo-creek-beach-q'))['project']
a=json.loads(call('/api/projects/demo-creek-beach-q/save',{'project':p}))['id']
f=json.loads(call('/api/projects/demo-fac-floor-2'))['project']
open(zp,'wb').write(call('/api/export/project',{'project':f}))
print(a)
EOF
) || fail "копия A или выгрузка этажа ($2)"
  echo "   $2: копия A=$A, ZIP этажа $(wc -c < "$TMP/floor_$2.zip") байт"
  ${TO:+$TO 1800} $UI_PY "$1/tests/big_import_ui.py" "http://127.0.0.1:$P/" "$D" "$A" "$TMP/floor_$2.zip" "$OUT/import_$2.json" "$TMP/shots_$2" 2>&1 | tail -1
  kill "$SERVER" 2>/dev/null; wait "$SERVER" 2>/dev/null; SERVER=
  cp "$TMP"/shots_$2/*.png "$OUT/" 2>/dev/null; for f in "$OUT"/import_B.png; do [ -f "$f" ] && mv "$f" "$OUT/import_B_$2.png"; done
}
TO=$(command -v timeout || command -v gtimeout || true)
echo "== $SHA: «Открыть проект ZIP» этажа поверх открытой копии A"
run "$PWD" now
echo "== мутация: web/ коммита $MUT (клиент без обработки stored)"
M=$TMP/mut; mkdir -p "$M" && git archive HEAD | tar -x -C "$M" && rm -rf "$M/web" && git archive $MUT web | tar -x -C "$M" || fail "git archive"
cp tests/big_import_ui.py "$M/tests/"
run "$M" mutation
$PY - "$OUT" "$SHA" <<'EOF'
import json,sys
from pathlib import Path
o=Path(sys.argv[1]);R={'sha':sys.argv[2]}
for k in ['now','mutation']:
    p=o/f'import_{k}.json';R[k]=json.loads(p.read_text()) if p.is_file() else None
    x=R[k] or {};print(f"   {k}: A={x.get('A')} B={x.get('B')} адрес ?project={x.get('pageQueryAfter')} A до/после {'равны' if x.get('shaA0')==x.get('shaA1') else 'РАЗНЫЕ'}, B изменён {x.get('shaB0')!=x.get('shaB1')}, потолок B {x.get('savedCeilingB')}, ошибки {x.get('errors')}")
(o/'result.json').write_text(json.dumps(R,ensure_ascii=False,indent=1))
EOF
echo "BIGIMPORT DONE"
