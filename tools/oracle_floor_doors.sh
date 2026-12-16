#!/bin/sh
# Oracle: floor of projects by video bounded by their walls; doors and windows added in the editor; doors visible in 3D.
# Clean: data only in a temporary directory (ROOMPLAN_DATA_DIR); pictures only with FLOOR_DOORS_PNG=<dir>.
set -u
cd "$(dirname "$0")/.." || exit 2
TMP=$(mktemp -d) || exit 2
SERVERS=
trap 'for p in $SERVERS; do kill "$p" 2>/dev/null; done; rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1 NODE_NO_WARNINGS=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
export ROOMPLAN_DATA_DIR="$TMP/data" DEMO_REQUIRE_SAMPLE=1
fail(){ echo "ORACLE FAIL: $*"; exit 1; }
for c in 2pPWHjMF8kU JbrOYz25KJI GV4ikRNXDRo CFlpfqnn2sE; do
  for f in result.json result_manh.json cloud.ply; do [ -f "sample/diag/$c/$f" ] || fail "нет sample/diag/$c/$f"; done
done
echo "== (а) oracle_tjunction.sh (в нём oracle_projects, oracle_shade и прежние)"
sh tools/oracle_tjunction.sh > "$TMP/tj.log" 2>&1 || { tail -30 "$TMP/tj.log"; fail "oracle_tjunction.sh красный"; }
tail -1 "$TMP/tj.log" | grep -qx 'ORACLE OK' || fail "oracle_tjunction.sh не закончился ORACLE OK"
echo "ok oracle_tjunction.sh: ORACLE OK"
UV_CACHE_DIR=${UV_CACHE_DIR:-$HOME/.cache/uv} uv venv -q --python 3.12 "$TMP/v" || fail "uv venv"
uv pip install -q --python "$TMP/v/bin/python" -r requirements.txt numpy trimesh pytest shapely matplotlib || fail "uv pip"
OLD_PATH=$PATH; export PATH="$TMP/v/bin:$PATH"
echo "== (б) синтетика пола; правила проёмов редактора (node)"
python tools/floor_doors_check.py synth > "$TMP/synth.log" 2>&1; rc=$?; grep -E '^(ok|FAIL|   )' "$TMP/synth.log"
[ $rc -eq 0 ] && tail -1 "$TMP/synth.log" | grep -q 'FLOOR DOORS SYNTH OK' || { tail -5 "$TMP/synth.log"; fail "синтетика пола"; }
node tests/test_openings.mjs > "$TMP/op.log" 2>&1 || { tail -20 "$TMP/op.log"; fail "test_openings.mjs"; }
tail -1 "$TMP/op.log"
echo "== (в) 4 квартиры × 2 версии result.json: пол против стен"
PNG=${FLOOR_DOORS_PNG:-}
python tools/floor_doors_check.py real --compare ${PNG:+--png "$PNG" --tag after} > "$TMP/real.log" 2>&1; rc=$?; grep -E '^(ok|FAIL|   )' "$TMP/real.log"
[ $rc -eq 0 ] && tail -1 "$TMP/real.log" | grep -q 'FLOOR DOORS REAL OK' || { tail -5 "$TMP/real.log"; fail "пол на квартирах"; }
echo "== (г) Chrome: «+ Дверь»/«+ Окно», перетаскивание, инспектор, 3D, сохранение, «Исходник», Delete/отмена"
python tools/build_demo_project.py --result sample/result.json --cad sample/real_cad_881309 --video sample/video_ls1280_fps30.mp4 --source-url https://real.host/doors --name "Квартира 881309" --out "$TMP/p.zip" > /dev/null || fail "сборка"
install(){ ROOMPLAN_DATA_DIR=$1 sh tools/install_demo.sh "$TMP/p.zip" sample/video_ls1280_fps30.mp4 apt881309 > /dev/null || fail "установка"; }
free_port(){ python -c "import socket;s=socket.socket();s.bind(('127.0.0.1',0));print(s.getsockname()[1]);s.close()"; }
serve(){  # app dir, data dir, port: leaves the server pid in SRV
  (cd "$1" && ROOMPLAN_DATA_DIR=$2 exec python server.py --port "$3") > "$TMP/s$3.log" 2>&1 &
  SRV=$!; SERVERS="$SERVERS $SRV"
  n=0; until curl -s --noproxy '*' -o /dev/null "http://127.0.0.1:$3/api/health"; do n=$((n+1)); [ $n -gt 30 ] && fail "сервер $3 не поднялся"; sleep 1; done
}
install "$TMP/d1"; P=$(free_port); serve "$PWD" "$TMP/d1" "$P"
PATH=$OLD_PATH PYTHONPATH=tests timeout 600 ${UI_PYTHON:-/usr/bin/python3} tests/doors_ui.py "http://127.0.0.1:$P/" apt881309 ${PNG:+"$PNG"} > "$TMP/ui.log" 2>&1; rc=$?
kill "$SRV" 2>/dev/null
grep -E '^ok' "$TMP/ui.log"
[ $rc -eq 0 ] && grep -q 'DOORS UI OK' "$TMP/ui.log" || { tail -20 "$TMP/ui.log"; fail "Chrome: двери и окна"; }
echo "== (д) негативный контроль"
C=$TMP/copy; mkdir "$C"
cp -r roomplan server.py web tests "$C"/ || fail "копия"  # a real copy: the server refuses files resolving outside its root
# 1. floor from the decoder contours, as before -> (в) red
sed "s|    faces=floorplan.rooms(p\['walls'\],p\['openings'\],tract,far) if tract else \[\]|    faces=[]|" roomplan/video_service.py > "$C/roomplan/video_service.py"
cmp -s roomplan/video_service.py "$C/roomplan/video_service.py" && fail "мутация пола ничего не изменила"
python tools/floor_doors_check.py real --root "$C" > "$TMP/mut_real.log" 2>&1 && fail "мутация «пол из контуров»: (в) зелёный"
grep -q '^FAIL .*пол вне стен' "$TMP/mut_real.log" || { tail -10 "$TMP/mut_real.log"; fail "мутация «пол из контуров»: (в) красный не из-за пола вне стен"; }
echo "ok мутация «пол из контуров тракта»: $(grep -c '^FAIL' "$TMP/mut_real.log") проверок (в) красные, напр. $(grep -m1 '^FAIL .*пол вне стен' "$TMP/mut_real.log" | cut -c1-90)"
python tools/floor_doors_check.py synth --root "$C" > "$TMP/mut_synth.log" 2>&1 && fail "мутация «пол из контуров»: синтетика зелёная"
echo "ok мутация «пол из контуров тракта»: синтетика красная, напр. $(grep -m1 '^FAIL' "$TMP/mut_synth.log" | cut -c1-110)"
cp roomplan/video_service.py "$C/roomplan/video_service.py"
# 2. Save does not write openings -> Chrome red
sed 's|{project:snapshot,thumbnail:shot}|{project:{...snapshot,openings:[]},thumbnail:shot}|' web/app.js > "$C/web/app.js"
cmp -s web/app.js "$C/web/app.js" && fail "мутация сохранения ничего не изменила"
install "$TMP/d2"; P=$(free_port); serve "$C" "$TMP/d2" "$P"
PATH=$OLD_PATH PYTHONPATH=tests timeout 600 ${UI_PYTHON:-/usr/bin/python3} tests/doors_ui.py "http://127.0.0.1:$P/" apt881309 > "$TMP/mut_ui.log" 2>&1; rc=$?
kill "$SRV" 2>/dev/null
[ $rc -eq 1 ] || { tail -20 "$TMP/mut_ui.log"; fail "мутация сохранения: Chrome код $rc, ожидался 1"; }
grep -q 'DOORS UI FAIL: после перезагрузки нет проёма' "$TMP/mut_ui.log" || { tail -20 "$TMP/mut_ui.log"; fail "мутация сохранения: Chrome красный не из-за проёмов"; }
echo "ok мутация «Сохранить не пишет проёмы»: $(grep -m1 'FAIL' "$TMP/mut_ui.log" | cut -c1-120)"
echo "ORACLE OK"
