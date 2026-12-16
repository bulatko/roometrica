#!/bin/sh
# Oracle: the floor of a project by video withstands coordinate outliers - the raster is bounded, a far-off wall
# neither blows it up nor changes the floor of the flat. Clean: everything in a temporary directory.
set -u
cd "$(dirname "$0")/.." || exit 2
TMP=$(mktemp -d) || exit 2
trap 'rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1 NODE_NO_WARNINGS=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
fail(){ echo "ORACLE FAIL: $*"; exit 1; }
BASE=1d15b75
git cat-file -e "$BASE^{commit}" 2>/dev/null || fail "нет коммита $BASE (пол до этой правки)"
echo "== (а) oracle_floor_doors.sh (в нём oracle_tjunction и прежние)"
sh tools/oracle_floor_doors.sh > "$TMP/fd.log" 2>&1 || { tail -30 "$TMP/fd.log"; fail "oracle_floor_doors.sh красный"; }
tail -1 "$TMP/fd.log" | grep -qx 'ORACLE OK' || fail "oracle_floor_doors.sh не закончился ORACLE OK"
echo "ok oracle_floor_doors.sh: ORACLE OK"
UV_CACHE_DIR=${UV_CACHE_DIR:-$HOME/.cache/uv} uv venv -q --python 3.12 "$TMP/v" || fail "uv venv"
uv pip install -q --python "$TMP/v/bin/python" -r requirements.txt numpy shapely || fail "uv pip"
PY=$TMP/v/bin/python
step(){  # name, log, args...: runs floor_bounds_check.py, prints its lines, fails unless "<NAME> OK"
  name=$1; log=$2; shift 2
  $PY tools/floor_bounds_check.py "$@" > "$log" 2>&1; rc=$?; grep -E '^(ok|FAIL|   )' "$log"
  [ $rc -eq 0 ] && tail -1 "$log" | grep -q "FLOOR BOUNDS $name OK" || { tail -5 "$log"; fail "$name"; }
}
echo "== (б) 2pPW + стена в (1e4, 1e4) и стена в 200 м"
step OUTLIER "$TMP/out.log" outlier
echo "== (в) план 60 × 60 м без выбросов"
step BIG "$TMP/big.log" big
echo "== (г) 8 вариантов sample/diag: площадь пола как в $BASE"
mkdir "$TMP/base" && git archive "$BASE" roomplan | tar -x -C "$TMP/base" || fail "архив $BASE"
$PY tools/floor_bounds_check.py areas --root "$TMP/base" > "$TMP/a_base.json" 2> "$TMP/a_base.err" || { tail -5 "$TMP/a_base.json" "$TMP/a_base.err"; fail "площади $BASE"; }
$PY tools/floor_bounds_check.py areas > "$TMP/a_new.json" 2> "$TMP/a_new.err" || { tail -5 "$TMP/a_new.json" "$TMP/a_new.err"; fail "площади"; }
step SAME "$TMP/same.log" same --a "$TMP/a_base.json" --b "$TMP/a_new.json"
echo "== (д) негативный контроль: без ограничения области"
C=$TMP/copy; mkdir "$C" && cp -r roomplan "$C"/ || fail "копия"
sed 's|^def outliers(walls):$|def outliers(walls):\n    return set()|' roomplan/floorplan.py > "$C/roomplan/floorplan.py"
cmp -s roomplan/floorplan.py "$C/roomplan/floorplan.py" && fail "мутация ничего не изменила"
$PY tools/floor_bounds_check.py outlier --root "$C" > "$TMP/mut.log" 2>&1 && fail "мутация: (б) зелёный"
grep -q '^FAIL пол квартиры' "$TMP/mut.log" || { tail -10 "$TMP/mut.log"; fail "мутация: (б) красный не из-за пола квартиры"; }
echo "ok мутация: (б) красный — $(grep -c '^FAIL' "$TMP/mut.log") проверки, напр. $(grep -m1 '^FAIL пол квартиры' "$TMP/mut.log" | cut -c1-140)"
echo "ORACLE OK"
