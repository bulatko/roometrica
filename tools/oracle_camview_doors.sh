#!/bin/sh
# Oracle: doors 75 % transparent in the render beside the video (web/camview.js), the editor's doors as before.
#  (а)+(б) tests/camview_doors_ui.py on 2pPW (sample/diag, built with --poses): every door mesh in the camview scene transparent,
#      opacity 0.25, the editor's doors opaque with their own materials, walls/windows unchanged; after a rebuild and after
#      "+ Дверь"; shot side by side at a moment facing a door -> $RPCAM_OUT/oracle/doors_<id>_<t>.png
#  (в) mutation: fadeDoors of web/camview.js emptied (doors as before the change in 7c073b6) -> red
#  (г) tools/oracle_camview.sh -> ORACLE OK
# Writes only into a temporary directory and $RPCAM_OUT/oracle. Needs x4 data (HOME_RO: cad/<id>, videos/<id>.mp4).
set -u
cd "$(dirname "$0")/.." || exit 2
TMP=$(mktemp -d) || exit 2
SERVER=
trap '[ -n "$SERVER" ] && kill "$SERVER" 2>/dev/null; rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1 NODE_NO_WARNINGS=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
fail(){ echo "ORACLE FAIL: $*"; exit 1; }
OUT=${RPCAM_OUT:-../camview_out}
DATA=${HOME_RO:-/home/jovyan/users/bulat/rp_phaseB/demo_20261110}
UI_PY=${UI_PYTHON:-/usr/bin/python3}
BASE=7c073b6
i=2pPWHjMF8kU
echo "== код $(git rev-parse --short HEAD)"
git cat-file -e "$BASE^{commit}" 2>/dev/null || fail "нет коммита $BASE"
UV_CACHE_DIR=${UV_CACHE_DIR:-$HOME/.cache/uv} uv venv -q --python 3.12 "$TMP/v" || fail "uv venv"
uv pip install -q --python "$TMP/v/bin/python" -r requirements.txt numpy || fail "uv pip"
PY=$TMP/v/bin/python
free_port(){ $PY -c "import socket;s=socket.socket();s.bind(('127.0.0.1',0));print(s.getsockname()[1]);s.close()"; }
serve(){  # tree project.zip video slug -> SERVER, URL
  D=$TMP/data_$4
  (cd "$1" && ROOMPLAN_DATA_DIR=$D sh tools/install_demo.sh "$2" "$3" "$4") > "$TMP/inst.log" 2>&1 || { cat "$TMP/inst.log"; fail "установка $4"; }
  P=$(free_port)
  (cd "$1" && ROOMPLAN_DATA_DIR=$D exec $PY server.py --port "$P") > "$TMP/s_$4.log" 2>&1 &
  SERVER=$!
  n=0; until curl -s --noproxy '*' -o /dev/null "http://127.0.0.1:$P/api/health"; do n=$((n+1)); [ $n -gt 60 ] && fail "сервер $4 не поднялся"; sleep 1; done
  URL=http://127.0.0.1:$P/
}
stop(){ kill "$SERVER" 2>/dev/null; wait "$SERVER" 2>/dev/null; SERVER=; }
$PY tools/build_demo_project.py --result "sample/diag/$i/result.json" --cad "$DATA/cad/$i" --cloud "sample/diag/$i/cloud.ply" --video "$DATA/videos/$i.mp4" \
  --source-url "https://www.youtube.com/watch?v=$i" --name "camview doors $i" --poses "sample/camview/$i/poses.json" --out "$TMP/p.zip" > "$TMP/build.log" 2>&1 \
  || { tail -5 "$TMP/build.log"; fail "сборка $i"; }
HERE=$(pwd)
echo "== (а)+(б) двери в рендере 0.25, в редакторе как было ($i)"
mkdir -p "$TMP/shots"
serve "$HERE" "$TMP/p.zip" "$DATA/videos/$i.mp4" doors
$UI_PY tests/camview_doors_ui.py "$URL" "$TMP/shots/doors_${i}_{t}.png" > "$TMP/ui.log" 2>&1 || { tail -15 "$TMP/ui.log"; fail "UI"; }
grep '^ok' "$TMP/ui.log"
stop
echo "== (в) мутация: web/camview.js без прозрачности дверей (fadeDoors пустая, как до правки в $BASE)"
M=$TMP/mut; mkdir "$M" && git archive HEAD | tar -x -C "$M" && ln -s "$HERE/sample" "$M/sample" || fail "копия"
sed 's/^  fadeDoors(){$/  fadeDoors(){return;/' web/camview.js > "$M/web/camview.js" || fail "мутация camview.js"
cmp -s web/camview.js "$M/web/camview.js" && fail "мутация ничего не изменила"
serve "$M" "$TMP/p.zip" "$DATA/videos/$i.mp4" mut
(cd "$M" && $UI_PY tests/camview_doors_ui.py "$URL") > "$TMP/mut.log" 2>&1 && { tail -5 "$TMP/mut.log"; fail "мутация: зелёный"; }
stop
grep -q '^UI FAIL: (а) открыт проект: в рендере двери не 0.25' "$TMP/mut.log" || { tail -8 "$TMP/mut.log"; fail "мутация красная не из-за дверей"; }
echo "ok мутация: $(grep -m1 '^UI FAIL' "$TMP/mut.log" | cut -c1-200)"
echo "== (г) oracle_camview.sh"
sh tools/oracle_camview.sh > "$TMP/cv.log" 2>&1; rc=$?
grep -E '^(ok GEOM|ok SAME|ok мутация)' "$TMP/cv.log" | cut -c1-120
[ $rc -eq 0 ] && tail -1 "$TMP/cv.log" | grep -qx 'ORACLE OK' || { tail -15 "$TMP/cv.log"; fail "oracle_camview.sh красный"; }
echo "ok oracle_camview.sh: ORACLE OK"
mkdir -p "$OUT/oracle" && cp "$TMP"/shots/doors_*.png "$OUT/oracle/" || fail "снимок двери"
echo "снимок: $(ls "$OUT/oracle" | grep '^doors_')"
echo "ORACLE OK"
