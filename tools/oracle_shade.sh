#!/bin/sh
# Oracle: GLB furniture without black faces. Clean: writes only into a temporary directory.
# DEMO_SHADE_SHOTS=<dir> also saves before/after screenshots of the worst views there.
set -u
cd "$(dirname "$0")/.." || exit 2
TMP=$(mktemp -d) || exit 2
SERVERS=
trap 'for p in $SERVERS; do kill "$p" 2>/dev/null; done; rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1 NODE_NO_WARNINGS=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
export ROOMPLAN_DATA_DIR="$TMP/data" DEMO_REQUIRE_SAMPLE=1
fail(){ echo "ORACLE FAIL: $*"; exit 1; }
[ -f sample/real_cad_881309/cad_objects.json ] && [ -f sample/result.json ] && [ -f sample/video_ls1280_fps30.mp4 ] || fail "нет sample/ с настоящим CAD"
[ -x "${CHROME:-/opt/google/chrome/chrome}" ] || fail "нет Chrome"
echo "== (а) oracle_multi.sh"
sh tools/oracle_multi.sh > "$TMP/multi.log" 2>&1 || { tail -30 "$TMP/multi.log"; fail "oracle_multi.sh красный"; }
tail -1 "$TMP/multi.log"
UV_CACHE_DIR=${UV_CACHE_DIR:-$HOME/.cache/uv} uv venv -q --python 3.12 "$TMP/v" || fail "uv venv"
uv pip install -q --python "$TMP/v/bin/python" -r requirements.txt numpy trimesh pytest || fail "uv pip"
OLD_PATH=$PATH; export PATH="$TMP/v/bin:$PATH"
cp -r sample/real_cad_881309 "$TMP/cad" || fail "копия CAD"
python tests/make_shade_glb.py "$TMP/cad/glb/016.glb" || fail "самодельный GLB"
python tools/build_demo_project.py --result sample/result.json --cad "$TMP/cad" --video sample/video_ls1280_fps30.mp4 --source-url https://real.host/shade --name "Проверка граней" --out "$TMP/p.zip" > /dev/null || fail "сборка"
sh tools/install_demo.sh "$TMP/p.zip" sample/video_ls1280_fps30.mp4 shade > /dev/null || fail "установка"
free_port(){ python -c "import socket;s=socket.socket();s.bind(('127.0.0.1',0));print(s.getsockname()[1]);s.close()"; }
serve(){  # dir, port: leaves the server pid in SRV
  (cd "$1" && exec python server.py --port "$2") > "$TMP/s$2.log" 2>&1 &
  SRV=$!; SERVERS="$SERVERS $SRV"
  n=0; until curl -s --noproxy '*' -o /dev/null "http://127.0.0.1:$2/api/health"; do n=$((n+1)); [ $n -gt 30 ] && fail "сервер $2 не поднялся"; sleep 1; done
}
shots(){ [ -n "${DEMO_SHADE_SHOTS:-}" ] && echo "$DEMO_SHADE_SHOTS/$1"; }
echo "== (б,в) яркость моделей с правкой"
P=$(free_port); serve "$PWD" "$P"
PATH=$OLD_PATH ${UI_PYTHON:-/usr/bin/python3} tests/demo_shade_ui.py "http://127.0.0.1:$P/" $(shots after) > "$TMP/after.log" 2>&1; rc=$?
kill "$SRV" 2>/dev/null
grep SHADE "$TMP/after.log"
[ $rc -eq 0 ] || { tail -20 "$TMP/after.log"; fail "модели темнее порога"; }
grep -q 'SHADE self OK' "$TMP/after.log" && grep -q 'SHADE real OK' "$TMP/after.log" || fail "нет обеих проверок"
echo "== (г) негативный контроль: правка отменена"
C=$TMP/copy; mkdir "$C"
cp -r roomplan server.py web "$C"/ || fail "копия"  # a real copy: the server refuses files resolving outside its root
sed '/^tuneAssetMaterial(m);$/d' web/scene.js > "$C/web/scene.js"
cmp -s web/scene.js "$C/web/scene.js" && fail "мутация ничего не изменила"
P=$(free_port); serve "$C" "$P"
PATH=$OLD_PATH ${UI_PYTHON:-/usr/bin/python3} tests/demo_shade_ui.py "http://127.0.0.1:$P/" $(shots before) > "$TMP/before.log" 2>&1; rc=$?
kill "$SRV" 2>/dev/null
grep SHADE "$TMP/before.log"
[ $rc -eq 1 ] || { tail -20 "$TMP/before.log"; fail "мутация: код $rc, ожидался 1"; }
grep -q 'SHADE self FAIL' "$TMP/before.log" && grep -q 'SHADE real FAIL' "$TMP/before.log" || fail "без правки краснеют не обе проверки"
echo "ORACLE OK"
