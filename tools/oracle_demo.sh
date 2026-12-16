#!/bin/sh
# Oracle of the demo zone. Clean: writes only into a temporary directory. Exit 0 only when everything holds.
set -u
cd "$(dirname "$0")/.." || exit 2
TMP=$(mktemp -d) || exit 2
trap 'rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1 NODE_NO_WARNINGS=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
export ROOMPLAN_DATA_DIR="$TMP/data"
# The app needs Python 3.9+ (str.removeprefix); the system python here is 3.8. A throwaway venv keeps the tree clean.
UV_CACHE_DIR=${UV_CACHE_DIR:-$HOME/.cache/uv} uv venv -q --python 3.12 "$TMP/v" || { echo "ORACLE FAIL: uv venv"; exit 1; }
uv pip install -q --python "$TMP/v/bin/python" -r requirements.txt numpy trimesh pytest || { echo "ORACLE FAIL: uv pip install"; exit 1; }
export PATH="$TMP/v/bin:$PATH"
fail(){ echo "ORACLE FAIL: $*"; exit 1; }
PYTEST="python3 -m pytest -q -p no:cacheprovider --color=no -W ignore"

[ -f sample/result.json ] && [ -f sample/cloud.ply ] && [ -f sample/video_ls1280_fps30.mp4 ] || fail "нет sample/ (result.json, cloud.ply, video_ls1280_fps30.mp4)"
[ -f tools/build_demo_project.py ] && [ -f tools/install_demo.sh ] && [ -f tests/test_demo_project.py ] || fail "нет файлов зоны"

echo "== (а,б,г,д) все тесты tests/, включая посадку, образец 881309 и панель"
DEMO_REQUIRE_SAMPLE=1 $PYTEST tests/ > "$TMP/all.log" 2>&1; rc=$?
tail -3 "$TMP/all.log"
[ $rc -eq 0 ] || { tail -40 "$TMP/all.log"; fail "pytest tests/ код $rc"; }
grep -qE '[0-9]+ skipped' "$TMP/all.log" && fail "есть пропущенные тесты"
for t in tests/*.mjs; do
  case "$t" in *demo_place.mjs) continue;; esac
  node "$t" > "$TMP/mjs.log" 2>&1 || { tail -20 "$TMP/mjs.log"; fail "$t"; }
  echo "ok $t"
done

echo "== (б) посадка: прогон именно проверок посадки"
$PYTEST tests/test_demo_project.py -k test_placement > "$TMP/place.log" 2>&1 || { tail -30 "$TMP/place.log"; fail "посадка"; }
tail -1 "$TMP/place.log"
grep -qE '^3 passed|[^0-9]3 passed' "$TMP/place.log" || fail "ожидалось 3 проверки посадки"

mutant(){  # name, sed expression: the sabotaged copy must turn the placement checks red
  m="$TMP/mutant_$1.py"; sed "$2" tools/build_demo_project.py > "$m"
  cmp -s tools/build_demo_project.py "$m" && fail "мутация $1 ничего не изменила"
  DEMO_TOOL="$m" $PYTEST tests/test_demo_project.py -k test_placement > "$TMP/$1.log" 2>&1; rc=$?
  [ $rc -eq 1 ] || { tail -20 "$TMP/$1.log"; fail "мутация $1: код $rc, ожидался 1 (красные проверки)"; }
  n=$(grep -c 'placement error' "$TMP/$1.log")
  [ "$n" -ge 3 ] || { tail -20 "$TMP/$1.log"; fail "мутация $1: красное не из-за ошибки посадки"; }
  echo "ok мутация $1: $(tail -1 "$TMP/$1.log")"
}
echo "== (в) негативный контроль: порча инструмента обязана краснеть"
mutant zero_alignment "s/^\( *\)phi,(ox,oz),floor=al\['rotationRad'\],al\['offset'\],al\['floorZ'\]  # alignment/\1phi,(ox,oz),floor=0.,(0.,0.),0./"
mutant yaw_sign "s/^\( *\)rotation=theta  # rotation sign/\1rotation=-theta/"

echo "ORACLE OK"
