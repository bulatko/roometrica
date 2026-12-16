#!/bin/sh
# Oracle: resize handles of furniture in 2D and 3D (web/resize.js, RoomScene.drawResizeHandles / resizeDown / resizeMove).
#  (а) node: tests/test_resize.mjs — side / corner / Shift / minimum 5 cm / wall-mounted stays on its wall
#  (б) Chrome: tests/resize_ui.py on the demo creek-beach-q (CAD models + camera track): mouse drags of the handles, Undo,
#      save -> reload, «Исходник» without handles, drag on the body moves; shots -> $RPCAM_OUT/oracle/resize_{2d,3d}.png
#  (в) mutation: web/ of 7c073b6 (before the handles) -> (а) and (б) red
#  (г) regressions: tests/test_wall_edit.mjs, tests/test_tjunction.mjs, tools/oracle_camview.sh
#  --quick: only (а), (г) node and (б) — a smoke run, never the acceptance
# Writes only into a temporary directory and $RPCAM_OUT/oracle. Needs RES_IN/creek-beach-q.zip and HOME_RO/videos/2pPWHjMF8kU.mp4 (x4).
set -u
cd "$(dirname "$0")/.." || exit 2
TMP=$(mktemp -d) || exit 2
SERVER=
trap '[ -n "$SERVER" ] && kill "$SERVER" 2>/dev/null; rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1 NODE_NO_WARNINGS=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
fail(){ echo "ORACLE FAIL: $*"; exit 1; }
BASE=7c073b6
OUT=${RPCAM_OUT:-../res_out}; SHOTS=$OUT/oracle
DATA=${HOME_RO:-/home/jovyan/users/bulat/rp_phaseB/demo_20261110}
ZIP=${RES_IN:-../res_in}/creek-beach-q.zip; VIDEO=$DATA/videos/2pPWHjMF8kU.mp4; SLUG=creek-beach-q
UI_PY=${UI_PYTHON:-/usr/bin/python3}
ROOT=$(pwd)
echo "== код $(git rev-parse --short HEAD 2>/dev/null || echo "${RPCAM_SHA:-?}")"
git cat-file -e "$BASE^{commit}" 2>/dev/null || fail "нет коммита $BASE"
[ -f "$ZIP" ] && [ -f "$VIDEO" ] || fail "нет демо-проекта $ZIP или видео $VIDEO"

echo "== (а) node: математика ручек"
node tests/test_resize.mjs > "$TMP/a.log" 2>&1 || { tail -15 "$TMP/a.log"; fail "tests/test_resize.mjs"; }
sed 's/^/   /' "$TMP/a.log"; tail -1 "$TMP/a.log" | grep -q '^RESIZE OK' || fail "tests/test_resize.mjs без RESIZE OK"

echo "== (г) node: правка стен и Т-стыки"
for t in tests/test_wall_edit.mjs tests/test_tjunction.mjs; do
  node "$t" > "$TMP/g.log" 2>&1 || { tail -15 "$TMP/g.log"; fail "$t"; }
  echo "ok $t: $(tail -1 "$TMP/g.log")"
done

UV_CACHE_DIR=${UV_CACHE_DIR:-$HOME/.cache/uv} uv venv -q --python 3.12 "$TMP/v" || fail "uv venv"
uv pip install -q --python "$TMP/v/bin/python" -r requirements.txt numpy || fail "uv pip"
PY=$TMP/v/bin/python
free_port(){ $PY -c "import socket;s=socket.socket();s.bind(('127.0.0.1',0));print(s.getsockname()[1]);s.close()"; }
serve(){  # app root, tag -> SERVER, URL
  D=$TMP/data_$2
  ( cd "$1" && ROOMPLAN_DATA_DIR=$D sh tools/install_demo.sh "$ZIP" "$VIDEO" "$SLUG" ) > "$TMP/inst.log" 2>&1 || { cat "$TMP/inst.log"; fail "установка $2"; }
  P=$(free_port)
  ( cd "$1" && ROOMPLAN_DATA_DIR=$D exec $PY server.py --port "$P" ) > "$TMP/s_$2.log" 2>&1 &
  SERVER=$!
  n=0; until curl -s --noproxy '*' -o /dev/null "http://127.0.0.1:$P/api/health"; do n=$((n+1)); [ $n -gt 60 ] && fail "сервер $2 не поднялся"; sleep 1; done
  URL=http://127.0.0.1:$P/
}
stop(){ kill "$SERVER" 2>/dev/null; wait "$SERVER" 2>/dev/null; SERVER=; }

echo "== (б) Chrome: ручки мышью на $SLUG"
mkdir -p "$TMP/shots"
serve "$ROOT" new
$UI_PY tests/resize_ui.py "$URL" "$SLUG" "$TMP/shots" > "$TMP/ui.log" 2>&1; rc=$?
stop
grep '^ok' "$TMP/ui.log" | sed 's/^/   /'
[ $rc -eq 0 ] && tail -1 "$TMP/ui.log" | grep -qx 'RESIZE UI OK' || { tail -15 "$TMP/ui.log"; fail "tests/resize_ui.py"; }
echo "ok tests/resize_ui.py: RESIZE UI OK"

[ "${1:-}" = --quick ] && { echo "QUICK OK (без (в) и oracle_camview)"; exit 0; }
echo "== (в) мутация: web/ из $BASE (до ручек)"
M=$TMP/mut; mkdir "$M" && git archive HEAD | tar -x -C "$M" || fail "архив HEAD"
rm -rf "$M/web" && git archive "$BASE" web | tar -x -C "$M" || fail "архив $BASE web"
diff -rq web "$M/web" > /dev/null && fail "мутация ничего не изменила"
( cd "$M" && node tests/test_resize.mjs ) > "$TMP/ma.log" 2>&1 && fail "мутация: (а) зелёный"
echo "ok мутация: (а) красный — $(grep -m1 -E 'Error|FAIL' "$TMP/ma.log" | cut -c1-160)"
serve "$M" mut
$UI_PY "$M/tests/resize_ui.py" "$URL" "$SLUG" > "$TMP/mui.log" 2>&1 && { stop; fail "мутация: (б) зелёный"; }
stop
grep -q '^UI FAIL: у выбранного предмета нет ручек' "$TMP/mui.log" || { tail -10 "$TMP/mui.log"; fail "мутация: (б) красный не из-за ручек"; }
echo "ok мутация: (б) красный — $(grep -m1 '^UI FAIL' "$TMP/mui.log")"

# (в2), (в4): the mutant is HEAD minus the commits of the handles (reversed in web/scene.js and web/resize.js), not whole
# files of the base: the files of a0d5c63 / 35f3668 lack what later app.js calls (replay: scene.replayHome / replayBegin /
# replayEnd), the page never leaves #scene-loading and the test dies on LOADED instead of on the handles.
unrevert(){  # dir commit... (newest first)
  d=$1; shift
  for c in "$@"; do git show --format= "$c" -- web/scene.js web/resize.js | (cd "$d" && git apply -R -C1) || fail "откат $c в мутанте"; done
}
echo "== (в2) мутация: HEAD без 7655b6c 35f3668 b59e5b3 в web/scene.js и web/resize.js (как a0d5c63: ручки глубины у навесных, радиус захвата 11 px всегда)"
M2=$TMP/mut2; mkdir "$M2" && git archive HEAD | tar -x -C "$M2" || fail "архив HEAD"
unrevert "$M2" b59e5b3 35f3668 7655b6c
cmp -s web/resize.js "$M2/web/resize.js" && fail "мутация (в2) не изменила web/resize.js"
git show a0d5c63:web/resize.js | cmp -s - "$M2/web/resize.js" || fail "мутация (в2): web/resize.js не равен a0d5c63"
serve "$M2" mut2
$UI_PY "$M2/tests/resize_ui.py" "$URL" "$SLUG" > "$TMP/m2ui.log" 2>&1 && { stop; fail "мутация (в2): зелёный"; }
stop
grep -q '^UI FAIL: середин' "$TMP/m2ui.log" || { tail -10 "$TMP/m2ui.log"; fail "мутация (в2): красный не из-за середины ТВ"; }
echo "ok мутация (в2): красный — $(grep -m1 '^UI FAIL' "$TMP/m2ui.log" | cut -c1-300)"
echo "== (в3) мутация: снимок PNG без скрытия ручек и маркера (список групп как в a0d5c63)"
M3=$TMP/mut3; mkdir "$M3" && git archive HEAD | tar -x -C "$M3" || fail "архив HEAD"
sed 's/this\.resizeHandles,this\.handles,this\.snapGuides,this\.preview,\.\.\.(this\.scene?\.children||\[\])\.filter(o=>o\.userData?\.cameraMarker)\]/]/' web/scene.js > "$M3/web/scene.js"
cmp -s web/scene.js "$M3/web/scene.js" && fail "мутация (в3) ничего не изменила"
serve "$M3" mut3
$UI_PY "$M3/tests/resize_ui.py" "$URL" "$SLUG" > "$TMP/m3ui.log" 2>&1 && { stop; fail "мутация (в3): зелёный"; }
stop
grep -q '^UI FAIL: PNG с выделением' "$TMP/m3ui.log" || { tail -10 "$TMP/m3ui.log"; fail "мутация (в3): красный не из-за снимка"; }
echo "ok мутация (в3): красный — $(grep -m1 '^UI FAIL' "$TMP/m3ui.log" | cut -c1-300)"

echo "== (в4) мутация: HEAD без b59e5b3 в web/scene.js (как 35f3668: радиус ручек по верхней грани, без минимума у ручки высоты)"
M4=$TMP/mut4; mkdir "$M4" && git archive HEAD | tar -x -C "$M4" || fail "архив HEAD"
unrevert "$M4" b59e5b3
cmp -s web/scene.js "$M4/web/scene.js" && fail "мутация (в4) ничего не изменила"
serve "$M4" mut4
$UI_PY "$M4/tests/resize_ui.py" "$URL" "$SLUG" > "$TMP/m4ui.log" 2>&1 && { stop; fail "мутация (в4): зелёный"; }
stop
grep -q '^UI FAIL: горизонт' "$TMP/m4ui.log" || { tail -10 "$TMP/m4ui.log"; fail "мутация (в4): красный не из-за ручки высоты у горизонта"; }
echo "ok мутация (в4): красный — $(grep -m1 '^UI FAIL' "$TMP/m4ui.log" | cut -c1-300)"

echo "== (г) tools/oracle_camview.sh"
sh tools/oracle_camview.sh > "$TMP/cv.log" 2>&1; rc=$?
[ $rc -eq 0 ] && tail -1 "$TMP/cv.log" | grep -qx 'ORACLE OK' || { tail -20 "$TMP/cv.log"; fail "oracle_camview.sh красный"; }
echo "ok oracle_camview.sh: $(grep -c '^ok' "$TMP/cv.log") строк ok, ORACLE OK"
# shots after oracle_camview (it recreates $SHOTS)
mkdir -p "$SHOTS" && cp "$TMP"/shots/resize_*.png "$SHOTS"/ && echo "ok снимки: $(cd "$SHOTS" && ls resize_*.png | tr '\n' ' ')"
echo "ORACLE OK"
