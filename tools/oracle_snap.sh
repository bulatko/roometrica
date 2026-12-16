#!/bin/sh
# Oracle: snapping while editing walls in 2D (web/editing.js snapEdit / snapWallOffset).
#  (а) node tests/test_snap.mjs
#  (б) Chrome tests/snap_ui.py on 2pPW (sample/diag, built with --poses): corner drag aligned exactly with a guide during the drag,
#      none after; "+ Стена" at ~88° exactly vertical; Alt and the switch off: not snapped; Undo; the edit in the render
#  (в) mutation: web/editing.js of c67b33a -> red
#  (г) tests/test_wall_edit.mjs, tests/test_tjunction.mjs, tools/oracle_camview_doors.sh (with oracle_camview.sh) green
# Writes only into a temporary directory and $RPCAM_OUT/oracle (snap_<id>.png). Needs x4 data (HOME_RO: cad/<id>, videos/<id>.mp4).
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
BASE=c67b33a
i=2pPWHjMF8kU
echo "== код $(git rev-parse --short HEAD)"
git cat-file -e "$BASE^{commit}" 2>/dev/null || fail "нет коммита $BASE"
echo "== (а) node tests/test_snap.mjs"
node tests/test_snap.mjs > "$TMP/a.log" 2>&1 || { tail -15 "$TMP/a.log"; fail "test_snap.mjs"; }
cat "$TMP/a.log"
echo "== (б) Chrome: привязка мышью ($i)"
UV_CACHE_DIR=${UV_CACHE_DIR:-$HOME/.cache/uv} uv venv -q --python 3.12 "$TMP/v" || fail "uv venv"
uv pip install -q --python "$TMP/v/bin/python" -r requirements.txt numpy || fail "uv pip"
PY=$TMP/v/bin/python
$PY tools/build_demo_project.py --result "sample/diag/$i/result.json" --cad "$DATA/cad/$i" --cloud "sample/diag/$i/cloud.ply" --video "$DATA/videos/$i.mp4" \
  --source-url "https://www.youtube.com/watch?v=$i" --name "snap $i" --poses "sample/camview/$i/poses.json" --out "$TMP/p.zip" > "$TMP/build.log" 2>&1 \
  || { tail -5 "$TMP/build.log"; fail "сборка $i"; }
D=$TMP/data
ROOMPLAN_DATA_DIR=$D sh tools/install_demo.sh "$TMP/p.zip" "$DATA/videos/$i.mp4" snap > "$TMP/inst.log" 2>&1 || { cat "$TMP/inst.log"; fail "установка"; }
P=$($PY -c "import socket;s=socket.socket();s.bind(('127.0.0.1',0));print(s.getsockname()[1]);s.close()")
ROOMPLAN_DATA_DIR=$D $PY server.py --port "$P" > "$TMP/s.log" 2>&1 &
SERVER=$!
n=0; until curl -s --noproxy '*' -o /dev/null "http://127.0.0.1:$P/api/health"; do n=$((n+1)); [ $n -gt 60 ] && fail "сервер не поднялся"; sleep 1; done
PYTHONPATH=tests $UI_PY tests/snap_ui.py "http://127.0.0.1:$P/" "$TMP/snap_$i.png" > "$TMP/b.log" 2>&1 || { tail -15 "$TMP/b.log"; fail "UI"; }
grep '^ok' "$TMP/b.log"
kill "$SERVER" 2>/dev/null; wait "$SERVER" 2>/dev/null; SERVER=
echo "== (в) мутация: web/editing.js из $BASE"
M=$TMP/mut; mkdir "$M" && git archive HEAD | tar -x -C "$M" || fail "копия"
git show "$BASE:web/editing.js" > "$M/web/editing.js" || fail "editing.js $BASE"
cmp -s web/editing.js "$M/web/editing.js" && fail "мутация ничего не изменила"
(cd "$M" && node tests/test_snap.mjs) > "$TMP/mut.log" 2>&1 && { cat "$TMP/mut.log"; fail "мутация: test_snap зелёный"; }
grep -Eq "does not provide an export named '(snapEdit|snapWallOffset|snapAngle)'" "$TMP/mut.log" || { tail -8 "$TMP/mut.log"; fail "мутация красная не из-за привязки"; }
echo "ok мутация: $(grep -m1 'SyntaxError' "$TMP/mut.log")"
echo "== (г) test_wall_edit, test_tjunction, oracle_camview_doors.sh"
for t in tests/test_wall_edit.mjs tests/test_tjunction.mjs; do
  node "$t" > "$TMP/t.log" 2>&1 || { tail -10 "$TMP/t.log"; fail "$t"; }
  echo "ok $t: $(tail -1 "$TMP/t.log")"
done
sh tools/oracle_camview_doors.sh > "$TMP/cd.log" 2>&1; rc=$?
[ $rc -eq 0 ] && tail -1 "$TMP/cd.log" | grep -qx 'ORACLE OK' || { tail -15 "$TMP/cd.log"; fail "oracle_camview_doors.sh красный"; }
echo "ok oracle_camview_doors.sh (и oracle_camview.sh): ORACLE OK"
mkdir -p "$OUT/oracle" && cp "$TMP/snap_$i.png" "$OUT/oracle/" || fail "снимок"
echo "снимок: $OUT/oracle/snap_$i.png"
echo "ORACLE OK"
