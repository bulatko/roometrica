#!/bin/sh
# Oracle: the real CAD of 881309 lands in the project. Clean: writes only into a temporary directory.
set -u
cd "$(dirname "$0")/.." || exit 2
TMP=$(mktemp -d) || exit 2
trap 'rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1 NODE_NO_WARNINGS=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
export ROOMPLAN_DATA_DIR="$TMP/data" DEMO_REQUIRE_SAMPLE=1
fail(){ echo "ORACLE FAIL: $*"; exit 1; }
[ -f sample/real_cad_881309/cad_objects.json ] && [ -f sample/result.json ] && [ -f sample/cloud.ply ] || fail "нет sample/real_cad_881309 или sample/result.json, cloud.ply"
echo "== старый оракул tools/oracle_demo.sh"
sh tools/oracle_demo.sh > "$TMP/demo.log" 2>&1 || { tail -30 "$TMP/demo.log"; fail "oracle_demo.sh красный"; }
tail -1 "$TMP/demo.log"
UV_CACHE_DIR=${UV_CACHE_DIR:-$HOME/.cache/uv} uv venv -q --python 3.12 "$TMP/v" || fail "uv venv"
uv pip install -q --python "$TMP/v/bin/python" -r requirements.txt numpy trimesh pytest || fail "uv pip"
export PATH="$TMP/v/bin:$PATH"
PYTEST="python -m pytest -q -p no:cacheprovider --color=no -W ignore -s"
echo "== (а,б,в,г) настоящий CAD 881309"
PYTHONPATH=tests $PYTEST tests/test_real_cad.py > "$TMP/real.log" 2>&1 || { tail -30 "$TMP/real.log"; fail "настоящий CAD"; }
grep REAL_CAD "$TMP/real.log"; tail -1 "$TMP/real.log"
echo "== (д) негативный контроль: сопоставление idx==id"
m="$TMP/mutant_idx.py"
sed "s/^def match_cad(items,objects):.*/&\n    return {i['idx']:i['idx'] for i in items if any(o.get('id')==i['idx'] for o in objects)}/" tools/build_demo_project.py > "$m"
cmp -s tools/build_demo_project.py "$m" && fail "мутация ничего не изменила"
DEMO_TOOL="$m" PYTHONPATH=tests $PYTEST tests/test_real_cad.py > "$TMP/mut.log" 2>&1; rc=$?
[ $rc -eq 1 ] || { tail -20 "$TMP/mut.log"; fail "мутация: код $rc, ожидался 1"; }
grep -qE "^E .*class mismatch: \[\(" "$TMP/mut.log" || { tail -20 "$TMP/mut.log"; fail "мутация красная не из-за классов"; }
echo "ok мутация idx==id: $(grep -E "^E .*class mismatch: \[\(" "$TMP/mut.log" | head -1 | cut -c1-170)"
echo "ORACLE OK"
