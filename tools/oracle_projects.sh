#!/bin/sh
# Oracle: local projects on the server, projects screen, wall editing, the source as received from video.
# Clean: data only in a temporary directory (ROOMPLAN_DATA_DIR). PROJECTS_SHOTS=<dir> also saves screenshots there.
set -u
cd "$(dirname "$0")/.." || exit 2
TMP=$(mktemp -d) || exit 2
SERVERS=
trap 'for p in $SERVERS; do kill "$p" 2>/dev/null; done; rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1 NODE_NO_WARNINGS=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
export ROOMPLAN_DATA_DIR="$TMP/data" DEMO_REQUIRE_SAMPLE=1
fail(){ echo "ORACLE FAIL: $*"; exit 1; }
[ -f sample/real_cad_881309/cad_objects.json ] && [ -f sample/result.json ] && [ -f sample/video_ls1280_fps30.mp4 ] || fail "нет sample/ с настоящим CAD и видео"
[ -x "${CHROME:-/opt/google/chrome/chrome}" ] || fail "нет Chrome"
echo "== (а) oracle_shade.sh (в нём все прежние оракулы)"
sh tools/oracle_shade.sh > "$TMP/shade.log" 2>&1 || { tail -30 "$TMP/shade.log"; fail "oracle_shade.sh красный"; }
tail -1 "$TMP/shade.log" | grep -qx 'ORACLE OK' || fail "oracle_shade.sh не закончился ORACLE OK"
tail -1 "$TMP/shade.log"
UV_CACHE_DIR=${UV_CACHE_DIR:-$HOME/.cache/uv} uv venv -q --python 3.12 "$TMP/v" || fail "uv venv"
uv pip install -q --python "$TMP/v/bin/python" -r requirements.txt numpy trimesh pytest || fail "uv pip"
OLD_PATH=$PATH; export PATH="$TMP/v/bin:$PATH"
echo "== (б) API: создать, список, открыть, сохранить, рестарт сервера, исходник, удаление, битый проект"
PYTHONPATH=tests python -m pytest -q -p no:cacheprovider --color=no -W ignore tests/test_projects.py > "$TMP/api.log" 2>&1 || { tail -30 "$TMP/api.log"; fail "API проектов"; }
tail -1 "$TMP/api.log"
node tests/test_wall_edit.mjs > "$TMP/wall.log" 2>&1 || { tail -20 "$TMP/wall.log"; fail "правка стен (editing.js)"; }
tail -1 "$TMP/wall.log"
echo "== (в) Chrome: экран проектов, правка стен, сохранение, перезагрузка, исходник"
python tools/build_demo_project.py --result sample/result.json --cad sample/real_cad_881309 --video sample/video_ls1280_fps30.mp4 --source-url https://real.host/projects --name "Квартира 881309" --out "$TMP/p.zip" > /dev/null || fail "сборка"
install(){ ROOMPLAN_DATA_DIR=$1 sh tools/install_demo.sh "$TMP/p.zip" sample/video_ls1280_fps30.mp4 apt881309 > /dev/null || fail "установка"; }
free_port(){ python -c "import socket;s=socket.socket();s.bind(('127.0.0.1',0));print(s.getsockname()[1]);s.close()"; }
serve(){  # app dir, data dir, port: leaves the server pid in SRV
  (cd "$1" && ROOMPLAN_DATA_DIR=$2 exec python server.py --port "$3") > "$TMP/s$3.log" 2>&1 &
  SRV=$!; SERVERS="$SERVERS $SRV"
  n=0; until curl -s --noproxy '*' -o /dev/null "http://127.0.0.1:$3/api/health"; do n=$((n+1)); [ $n -gt 30 ] && fail "сервер $3 не поднялся"; sleep 1; done
}
install "$TMP/d1"; SHA=$(sha256sum "$TMP/d1/demo_project/apt881309.zip" | cut -d' ' -f1)
P=$(free_port); serve "$PWD" "$TMP/d1" "$P"
PATH=$OLD_PATH timeout 600 ${UI_PYTHON:-/usr/bin/python3} tests/projects_ui.py "http://127.0.0.1:$P/" apt881309 ${PROJECTS_SHOTS:-} > "$TMP/ui.log" 2>&1; rc=$?
kill "$SRV" 2>/dev/null
grep -E '^(ok|PROJECTS)' "$TMP/ui.log"
[ $rc -eq 0 ] && grep -q 'PROJECTS UI OK' "$TMP/ui.log" || { tail -20 "$TMP/ui.log"; fail "Chrome E2E"; }
[ "$(sha256sum "$TMP/d1/demo_project/apt881309.zip" | cut -d' ' -f1)" = "$SHA" ] || fail "демо-архив изменился"
L=$(ls "$TMP/d1/projects" | grep -E '^[0-9a-f]{12}$' | head -1); [ -n "$L" ] || fail "локальная копия не создана"
[ "$(sha256sum "$TMP/d1/projects/$L/source.zip" | cut -d' ' -f1)" = "$SHA" ] || fail "исходник копии не байт-в-байт демо-архив"
echo "ok демо-архив и исходник копии байт-в-байт прежние ($SHA)"
echo "== (г) негативный контроль: «Сохранить» не пишет на сервер"
C=$TMP/copy; mkdir "$C"
cp -r roomplan server.py web "$C"/ || fail "копия"  # a real copy: the server refuses files resolving outside its root
sed 's|^ const r=await api(`/api/projects/${encodeURIComponent(currentId)}/save`,{project:snapshot,thumbnail:shot});  // server save$| const r={id:currentId};|' web/app.js > "$C/web/app.js"
cmp -s web/app.js "$C/web/app.js" && fail "мутация ничего не изменила"
install "$TMP/d2"; P=$(free_port); serve "$C" "$TMP/d2" "$P"
PATH=$OLD_PATH timeout 600 ${UI_PYTHON:-/usr/bin/python3} tests/projects_ui.py "http://127.0.0.1:$P/" apt881309 > "$TMP/mut.log" 2>&1; rc=$?
kill "$SRV" 2>/dev/null
[ $rc -eq 1 ] || { tail -20 "$TMP/mut.log"; fail "мутация: код $rc, ожидался 1"; }
grep -q '^PROJECTS UI FAIL: после перезагрузки' "$TMP/mut.log" || { tail -20 "$TMP/mut.log"; fail "мутация красная не из-за потери правок после перезагрузки"; }
echo "ok мутация: $(grep '^PROJECTS UI FAIL' "$TMP/mut.log" | cut -c1-140)"
echo "ORACLE OK"
