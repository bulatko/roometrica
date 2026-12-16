#!/bin/sh
# Oracle: the camera of the current video frame in the editor's 2D/3D scene (web/camview.js CameraMarker).
#  (а) tests/cammarker_ui.py on 2pPW with a track (t1, t2, back to t1; 3D and 2D; screen position; not in the render beside
#      the video; a click on it selects as without it; the switch) and on 2pPW without a track (no marker, no switch)
#  (б) mutation: web/ of 2679f29 -> red
#  (в) tools/oracle_snap.sh green (it runs oracle_camview_doors.sh and oracle_camview.sh)
# Writes only into a temporary directory and $RPCAM_OUT/oracle (marker_*.png). Needs x4 data (HOME_RO: cad/<id>, videos/<id>.mp4).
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
BASE=2679f29
i=2pPWHjMF8kU
HERE=$(pwd)
echo "== код $(git rev-parse --short HEAD)"
git cat-file -e "$BASE^{commit}" 2>/dev/null || fail "нет коммита $BASE"
UV_CACHE_DIR=${UV_CACHE_DIR:-$HOME/.cache/uv} uv venv -q --python 3.12 "$TMP/v" || fail "uv venv"
uv pip install -q --python "$TMP/v/bin/python" -r requirements.txt numpy || fail "uv pip"
PY=$TMP/v/bin/python
build(){  # out [extra args]
  out=$1; shift
  $PY tools/build_demo_project.py --result "sample/diag/$i/result.json" --cad "$DATA/cad/$i" --cloud "sample/diag/$i/cloud.ply" --video "$DATA/videos/$i.mp4" \
    --source-url "https://www.youtube.com/watch?v=$i" --name "marker $i" --out "$out" "$@" > "$TMP/build.log" 2>&1 || { tail -5 "$TMP/build.log"; fail "сборка $out"; }
}
serve(){  # tree project.zip slug -> SERVER, URL
  D=$TMP/data_$3
  (cd "$1" && ROOMPLAN_DATA_DIR=$D sh tools/install_demo.sh "$2" "$DATA/videos/$i.mp4" "$3") > "$TMP/inst.log" 2>&1 || { cat "$TMP/inst.log"; fail "установка $3"; }
  P=$($PY -c "import socket;s=socket.socket();s.bind(('127.0.0.1',0));print(s.getsockname()[1]);s.close()")
  (cd "$1" && ROOMPLAN_DATA_DIR=$D exec $PY server.py --port "$P") > "$TMP/s_$3.log" 2>&1 &
  SERVER=$!
  n=0; until curl -s --noproxy '*' -o /dev/null "http://127.0.0.1:$P/api/health"; do n=$((n+1)); [ $n -gt 60 ] && fail "сервер $3 не поднялся"; sleep 1; done
  URL=http://127.0.0.1:$P/
}
stop(){ kill "$SERVER" 2>/dev/null; wait "$SERVER" 2>/dev/null; SERVER=; }
build "$TMP/track.zip" --poses "sample/camview/$i/poses.json"
build "$TMP/plain.zip"
echo "== (а) маркер камеры: проект с треком ($i)"
mkdir -p "$TMP/shots"
serve "$HERE" "$TMP/track.zip" track
$UI_PY tests/cammarker_ui.py "$URL" --shots "$TMP/shots" --tag "$i" > "$TMP/a.log" 2>&1 || { tail -15 "$TMP/a.log"; fail "UI с треком"; }
grep '^ok' "$TMP/a.log"
stop
echo "== (а) проект без трека"
serve "$HERE" "$TMP/plain.zip" plain
$UI_PY tests/cammarker_ui.py "$URL" --no-track > "$TMP/a2.log" 2>&1 || { tail -15 "$TMP/a2.log"; fail "UI без трека"; }
grep '^ok' "$TMP/a2.log"
stop
echo "== (б) мутация: web/ из $BASE"
M=$TMP/mut; mkdir "$M" && git archive HEAD | tar -x -C "$M" && rm -rf "$M/web" && mkdir "$M/web" && git archive "$BASE" web | tar -x -C "$M" || fail "копия"
diff -rq web "$M/web" > /dev/null && fail "мутация ничего не изменила"
serve "$M" "$TMP/track.zip" mut
(cd "$M" && $UI_PY tests/cammarker_ui.py "$URL") > "$TMP/mut.log" 2>&1 && { tail -5 "$TMP/mut.log"; fail "мутация: зелёный"; }
stop
grep -q '^UI FAIL: .*маркер' "$TMP/mut.log" || grep -q '^UI FAIL: переключатель «Камера видео»' "$TMP/mut.log" || { tail -8 "$TMP/mut.log"; fail "мутация красная не из-за маркера"; }
echo "ok мутация: $(grep -m1 '^UI FAIL' "$TMP/mut.log" | cut -c1-200)"
echo "== (в) oracle_snap.sh (в нём oracle_camview_doors.sh и oracle_camview.sh)"
sh tools/oracle_snap.sh > "$TMP/snap.log" 2>&1; rc=$?
grep -E '^ok (oracle_camview_doors|tests/test_)' "$TMP/snap.log"
[ $rc -eq 0 ] && tail -1 "$TMP/snap.log" | grep -qx 'ORACLE OK' || { tail -15 "$TMP/snap.log"; fail "oracle_snap.sh красный"; }
echo "ok oracle_snap.sh: ORACLE OK"
mkdir -p "$OUT/oracle" && cp "$TMP"/shots/marker_*.png "$OUT/oracle/" || fail "снимки"
echo "снимки: $(ls "$OUT/oracle" | grep '^marker_' | tr '\n' ' ')"
echo "ORACLE OK"
