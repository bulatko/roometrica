#!/bin/sh
# Oracle: partitions ending on the middle of a wall (T-junctions) stay on it when the wall is moved or its corner dragged.
# Clean: data only in a temporary directory (ROOMPLAN_DATA_DIR).
set -u
cd "$(dirname "$0")/.." || exit 2
TMP=$(mktemp -d) || exit 2
SERVERS=
trap 'for p in $SERVERS; do kill "$p" 2>/dev/null; done; rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1 NODE_NO_WARNINGS=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
export ROOMPLAN_DATA_DIR="$TMP/data" DEMO_REQUIRE_SAMPLE=1
fail(){ echo "ORACLE FAIL: $*"; exit 1; }
[ -f sample/real_cad_881309/cad_objects.json ] && [ -f sample/result.json ] && [ -f sample/video_ls1280_fps30.mp4 ] || fail "нет sample/ с настоящим CAD и видео"
echo "== (а) oracle_projects.sh"
sh tools/oracle_projects.sh > "$TMP/projects.log" 2>&1 || { tail -30 "$TMP/projects.log"; fail "oracle_projects.sh красный"; }
tail -1 "$TMP/projects.log" | grep -qx 'ORACLE OK' || fail "oracle_projects.sh не закончился ORACLE OK"
echo "ok oracle_projects.sh: ORACLE OK"
echo "== (б) node: Т-перегородка при переносе стены и угла"
node tests/test_tjunction.mjs > "$TMP/tj.log" 2>&1 || { tail -20 "$TMP/tj.log"; fail "test_tjunction.mjs"; }
tail -1 "$TMP/tj.log"
UV_CACHE_DIR=${UV_CACHE_DIR:-$HOME/.cache/uv} uv venv -q --python 3.12 "$TMP/v" || fail "uv venv"
uv pip install -q --python "$TMP/v/bin/python" -r requirements.txt numpy trimesh pytest || fail "uv pip"
OLD_PATH=$PATH; export PATH="$TMP/v/bin:$PATH"
echo "== (в) Chrome: перенос стены с Т-примыканием на настоящем архиве, сохранение, перезагрузка"
python tools/build_demo_project.py --result sample/result.json --cad sample/real_cad_881309 --video sample/video_ls1280_fps30.mp4 --source-url https://real.host/tjunction --name "Квартира 881309" --out "$TMP/p.zip" > /dev/null || fail "сборка"
install(){ ROOMPLAN_DATA_DIR=$1 sh tools/install_demo.sh "$TMP/p.zip" sample/video_ls1280_fps30.mp4 apt881309 > /dev/null || fail "установка"; }
free_port(){ python -c "import socket;s=socket.socket();s.bind(('127.0.0.1',0));print(s.getsockname()[1]);s.close()"; }
serve(){  # app dir, data dir, port: leaves the server pid in SRV
  (cd "$1" && ROOMPLAN_DATA_DIR=$2 exec python server.py --port "$3") > "$TMP/s$3.log" 2>&1 &
  SRV=$!; SERVERS="$SERVERS $SRV"
  n=0; until curl -s --noproxy '*' -o /dev/null "http://127.0.0.1:$3/api/health"; do n=$((n+1)); [ $n -gt 30 ] && fail "сервер $3 не поднялся"; sleep 1; done
}
install "$TMP/d1"; P=$(free_port); serve "$PWD" "$TMP/d1" "$P"
PATH=$OLD_PATH PYTHONPATH=tests timeout 600 ${UI_PYTHON:-/usr/bin/python3} tests/tjunction_ui.py "http://127.0.0.1:$P/" apt881309 > "$TMP/ui.log" 2>&1; rc=$?
kill "$SRV" 2>/dev/null
grep -E '^ok' "$TMP/ui.log"
[ $rc -eq 0 ] && grep -q 'TJUNCTION UI OK' "$TMP/ui.log" || { tail -20 "$TMP/ui.log"; fail "Chrome: Т-примыкание"; }
echo "== (г) негативный контроль: без Т-примыканий"
C=$TMP/copy; mkdir "$C"
cp -r roomplan server.py web tests "$C"/ || fail "копия"  # a real copy: the server refuses files resolving outside its root
sed 's|^function followTees(project,links){|function followTees(project,links){return;|' web/editing.js > "$C/web/editing.js"
cmp -s web/editing.js "$C/web/editing.js" && fail "мутация ничего не изменила"
(cd "$C" && node tests/test_tjunction.mjs) > "$TMP/mut_node.log" 2>&1 && fail "мутация: node-тест зелёный"
grep -q 'конец перегородки не на стене' "$TMP/mut_node.log" || { tail -10 "$TMP/mut_node.log"; fail "мутация: node-тест красный не из-за Т-примыкания"; }
echo "ok мутация (б): $(grep -m1 -o 'AssertionError.*' "$TMP/mut_node.log" | cut -c1-110)"
install "$TMP/d2"; P=$(free_port); serve "$C" "$TMP/d2" "$P"
PATH=$OLD_PATH PYTHONPATH=tests timeout 600 ${UI_PYTHON:-/usr/bin/python3} tests/tjunction_ui.py "http://127.0.0.1:$P/" apt881309 > "$TMP/mut_ui.log" 2>&1; rc=$?
kill "$SRV" 2>/dev/null
[ $rc -eq 1 ] || { tail -20 "$TMP/mut_ui.log"; fail "мутация: Chrome код $rc, ожидался 1"; }
grep -q 'FAIL: конец .* отстал от стены' "$TMP/mut_ui.log" || { tail -20 "$TMP/mut_ui.log"; fail "мутация: Chrome красный не из-за Т-примыкания"; }
echo "ok мутация (в): $(grep -m1 'FAIL' "$TMP/mut_ui.log" | cut -c1-140)"
echo "ORACLE OK"
