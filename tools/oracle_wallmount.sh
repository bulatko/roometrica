#!/bin/sh
# Oracle: wall-mounted items attach to new and edited walls, slide along their own wall (hysteresis of the wall and of the side),
# follow their wall when it is moved, its corner dragged or it is deleted; Undo, save and reload keep them.
#  (а) node: tests/test_wallmount.mjs, tests/test_wall_edit.mjs, tests/test_tjunction.mjs
#  (б) Chrome, mouse in 2D on the real 881309 archive: tests/wallmount_ui.py -> WALLMOUNT UI OK («+ Стена»: one wall per press, Esc cancels)
#  (в) mutation: web/editing.js, web/app.js and web/index.html of 2679f29 (c67b33a + wall snapping, no wall-mount fixes) -> node test red, Chrome red with the defects listed
#  (г) tools/oracle_camview_doors.sh -> ORACLE OK
#  --repro: only the Chrome scenario on that code, its "ok/DEFECT" lines printed, exit 0 (the list "before the fix").
# Clean: data only in a temporary directory (ROOMPLAN_DATA_DIR).
set -u
cd "$(dirname "$0")/.." || exit 2
BASE=2679f29  # code without the wall-mount fixes: c67b33a + wall snapping (camview-20261112), merged here
TMP=$(mktemp -d) || exit 2
SERVERS=
trap 'for p in $SERVERS; do kill "$p" 2>/dev/null; done; rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1 NODE_NO_WARNINGS=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
export ROOMPLAN_DATA_DIR="$TMP/data" DEMO_REQUIRE_SAMPLE=1
fail(){ echo "ORACLE FAIL: $*"; exit 1; }
REPRO=; [ "${1:-}" = --repro ] && REPRO=1
[ -f sample/real_cad_881309/cad_objects.json ] && [ -f sample/result.json ] && [ -f sample/video_ls1280_fps30.mp4 ] || fail "нет sample/ с настоящим CAD и видео"
echo "== код $(git rev-parse --short HEAD 2>/dev/null || echo "${RPCAM_SHA:-?}"), база мутации $BASE"
C=$TMP/copy; mkdir "$C"
cp -r roomplan server.py web tests tools "$C"/ || fail "копия"  # a real copy: the server refuses files resolving outside its root
# the mutant is a self-consistent old page: app.js, editing.js and the index.html they were written for (17.11: the new page lost
# elements the old app.js binds at load — #custom-button, #pan-view — and the mutant died before its defects)
for f in web/editing.js web/app.js web/index.html; do git show "$BASE:$f" > "$C/$f" || fail "git show $BASE:$f"; done
if [ -z "$REPRO" ]; then
  echo "== (а) node"
  for t in test_wallmount test_wall_edit test_tjunction; do
    node tests/$t.mjs > "$TMP/$t.log" 2>&1 || { tail -20 "$TMP/$t.log"; fail "$t.mjs"; }
    echo "ok $t.mjs: $(tail -1 "$TMP/$t.log")"
  done
fi
UV_CACHE_DIR=${UV_CACHE_DIR:-$HOME/.cache/uv} uv venv -q --python 3.12 "$TMP/v" || fail "uv venv"
uv pip install -q --python "$TMP/v/bin/python" -r requirements.txt numpy trimesh || fail "uv pip"
OLD_PATH=$PATH; export PATH="$TMP/v/bin:$PATH"
python tools/build_demo_project.py --result sample/result.json --cad sample/real_cad_881309 --video sample/video_ls1280_fps30.mp4 --source-url https://real.host/wallmount --name "Квартира 881309" --out "$TMP/p.zip" > /dev/null || fail "сборка"
install(){ ROOMPLAN_DATA_DIR=$1 sh tools/install_demo.sh "$TMP/p.zip" sample/video_ls1280_fps30.mp4 apt881309 > /dev/null || fail "установка"; }
free_port(){ python -c "import socket;s=socket.socket();s.bind(('127.0.0.1',0));print(s.getsockname()[1]);s.close()"; }
serve(){  # app dir, data dir, port: leaves the server pid in SRV
  (cd "$1" && ROOMPLAN_DATA_DIR=$2 exec python server.py --port "$3") > "$TMP/s$3.log" 2>&1 &
  SRV=$!; SERVERS="$SERVERS $SRV"
  n=0; until curl -s --noproxy '*' -o /dev/null "http://127.0.0.1:$3/api/health"; do n=$((n+1)); [ $n -gt 30 ] && fail "сервер $3 не поднялся"; sleep 1; done
}
ui(){  # app dir, data dir, log: runs the Chrome scenario, leaves its code in rc
  install "$2"; P=$(free_port); serve "$1" "$2" "$P"
  PATH=$OLD_PATH PYTHONPATH=tests timeout 900 ${UI_PYTHON:-/usr/bin/python3} tests/wallmount_ui.py "http://127.0.0.1:$P/" apt881309 > "$3" 2>&1; rc=$?
  kill "$SRV" 2>/dev/null
}
if [ -n "$REPRO" ]; then
  echo "== до правки: Chrome-сценарий на web/editing.js, web/app.js и web/index.html из $BASE"
  ui "$C" "$TMP/d0" "$TMP/repro.log"; cat "$TMP/repro.log"; echo "repro rc $rc"
  exit 0
fi
echo "== (б) Chrome: новые стены, перенос, правка и удаление стены, Undo, сохранение"
ui "$PWD" "$TMP/d1" "$TMP/ui.log"
grep -E '^(ok|note|site|DEFECT)' "$TMP/ui.log"
[ $rc -eq 0 ] && grep -q 'WALLMOUNT UI OK' "$TMP/ui.log" || { tail -20 "$TMP/ui.log"; fail "Chrome: навесные предметы"; }
echo "== (в) мутация: web/editing.js, web/app.js и web/index.html из $BASE"
(cd "$C" && node tests/test_wallmount.mjs) > "$TMP/mut_node.log" 2>&1 && fail "мутация: node-тест зелёный"
echo "ok мутация (а): $(grep -m1 -o 'AssertionError.*' "$TMP/mut_node.log" | cut -c1-160)"
ui "$C" "$TMP/d2" "$TMP/mut_ui.log"
[ $rc -eq 1 ] || { tail -20 "$TMP/mut_ui.log"; fail "мутация: Chrome код $rc, ожидался 1"; }
n=$(grep -c '^DEFECT' "$TMP/mut_ui.log")
[ "$n" -ge 5 ] || { tail -20 "$TMP/mut_ui.log"; fail "мутация: Chrome красный, но дефектов $n (< 5)"; }
echo "ok мутация (б): Chrome красный, дефектов $n:"; grep '^DEFECT' "$TMP/mut_ui.log"
echo "== (г) oracle_camview_doors.sh"
PATH=$OLD_PATH sh tools/oracle_camview_doors.sh > "$TMP/doors.log" 2>&1 || { tail -30 "$TMP/doors.log"; fail "oracle_camview_doors.sh красный"; }
tail -1 "$TMP/doors.log" | grep -qx 'ORACLE OK' || fail "oracle_camview_doors.sh не закончился ORACLE OK"
echo "ok oracle_camview_doors.sh: ORACLE OK"
echo "ORACLE OK"
