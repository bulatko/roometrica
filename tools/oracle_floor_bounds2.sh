#!/bin/sh
# Oracle: memory of the floor construction is bounded for any input - long thin plans (rotated D x D canvases)
# and plans of 1-3 walls with an outlier. Clean: everything in a temporary directory.
set -u
cd "$(dirname "$0")/.." || exit 2
TMP=$(mktemp -d) || exit 2
trap 'rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1 NODE_NO_WARNINGS=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
fail(){ echo "ORACLE FAIL: $*"; exit 1; }
BASE=c2e546a
git cat-file -e "$BASE^{commit}" 2>/dev/null || fail "нет коммита $BASE"
echo "== (а) oracle_floor_bounds.sh (в нём oracle_floor_doors и прежние)"
sh tools/oracle_floor_bounds.sh > "$TMP/fb.log" 2>&1 || { tail -30 "$TMP/fb.log"; fail "oracle_floor_bounds.sh красный"; }
tail -1 "$TMP/fb.log" | grep -qx 'ORACLE OK' || fail "oracle_floor_bounds.sh не закончился ORACLE OK"
echo "ok oracle_floor_bounds.sh: ORACLE OK"
UV_CACHE_DIR=${UV_CACHE_DIR:-$HOME/.cache/uv} uv venv -q --python 3.12 "$TMP/v" || fail "uv venv"
uv pip install -q --python "$TMP/v/bin/python" -r requirements.txt numpy shapely || fail "uv pip"
PY=$TMP/v/bin/python
step(){  # name, log, args...
  name=$1; log=$2; shift 2
  $PY tools/floor_bounds_check.py "$@" > "$log" 2>&1; rc=$?; grep -E '^(ok|FAIL|   )' "$log"
  [ $rc -eq 0 ] && tail -1 "$log" | grep -q "FLOOR BOUNDS $name OK" || { tail -5 "$log"; fail "$name"; }
}
echo "== (б) вытянутые планы 150 × 2 м и 400 × 2 м"
step LONG "$TMP/long.log" long
echo "== (в) 3 стены, одна в (1e4, 1e4)"
step FEW "$TMP/few.log" few
echo "== (г) 8 вариантов sample/diag: площадь пола как в $BASE"
mkdir "$TMP/base" && git archive "$BASE" roomplan | tar -x -C "$TMP/base" || fail "архив $BASE"
$PY tools/floor_bounds_check.py areas --root "$TMP/base" > "$TMP/a_base.json" 2>&1 || { tail -5 "$TMP/a_base.json"; fail "площади $BASE"; }
$PY tools/floor_bounds_check.py areas > "$TMP/a_new.json" 2>&1 || { tail -5 "$TMP/a_new.json"; fail "площади"; }
step SAME "$TMP/same.log" same --a "$TMP/a_base.json" --b "$TMP/a_new.json"
echo "== (д) негативный контроль: потолок только по w*h"
C=$TMP/copy; mkdir "$C" && cp -r roomplan "$C"/ || fail "копия"
sed 's|,math.sqrt((48\*sx\*sz+8\*(sx\*sx+sz\*sz))/MAX_BYTES)\*1.001)$|)|' roomplan/floorplan.py > "$C/roomplan/floorplan.py"
cmp -s roomplan/floorplan.py "$C/roomplan/floorplan.py" && fail "мутация ничего не изменила"
$PY tools/floor_bounds_check.py long --root "$C" > "$TMP/mut.log" 2>&1 && fail "мутация: (б) зелёный"
grep -q '^FAIL .*пик памяти' "$TMP/mut.log" || { tail -10 "$TMP/mut.log"; fail "мутация: (б) красный не из-за памяти"; }
echo "ok мутация: (б) красный — $(grep -m1 '^FAIL' "$TMP/mut.log")"
echo "ORACLE OK"
