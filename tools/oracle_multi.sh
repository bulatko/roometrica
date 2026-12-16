#!/bin/sh
# Oracle: several demo projects, switching in the panel. Clean: writes only into a temporary directory.
set -u
cd "$(dirname "$0")/.." || exit 2
TMP=$(mktemp -d) || exit 2
SERVERS=
trap 'for p in $SERVERS; do kill "$p" 2>/dev/null; done; rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1 NODE_NO_WARNINGS=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
export ROOMPLAN_DATA_DIR="$TMP/data" DEMO_REQUIRE_SAMPLE=1
fail(){ echo "ORACLE FAIL: $*"; exit 1; }
[ -f sample/real_cad_881309/cad_objects.json ] && [ -f sample/video_ls1280_fps30.mp4 ] || fail "нет sample/ с настоящим CAD и видео"
echo "== (а) старые оракулы (oracle_real_cad.sh запускает и oracle_demo.sh)"
sh tools/oracle_real_cad.sh > "$TMP/real.log" 2>&1 || { tail -30 "$TMP/real.log"; fail "oracle_real_cad.sh / oracle_demo.sh"; }
grep -c 'ORACLE OK' "$TMP/real.log" | grep -qx 2 || fail "ожидались оба ORACLE OK"
tail -1 "$TMP/real.log"
UV_CACHE_DIR=${UV_CACHE_DIR:-$HOME/.cache/uv} uv venv -q --python 3.12 "$TMP/v" || fail "uv venv"
uv pip install -q --python "$TMP/v/bin/python" -r requirements.txt numpy trimesh pytest || fail "uv pip"
PY_BIN=$TMP/v/bin/python
OLD_PATH=$PATH; export PATH="$TMP/v/bin:$PATH"
PYTEST="python -m pytest -q -p no:cacheprovider --color=no -W ignore"
echo "== (б) установка и выдача двух проектов"
PYTHONPATH=tests $PYTEST tests/test_multi_demo.py > "$TMP/multi.log" 2>&1 || { tail -30 "$TMP/multi.log"; fail "установка и выдача"; }
tail -1 "$TMP/multi.log"
echo "== (г) негативный контроль: выдача всегда по умолчанию"
C=$TMP/copy; mkdir "$C"
cp -r roomplan tests tools server.py requirements.txt "$C"/ && ln -s "$PWD/web" "$C/web" && ln -s "$PWD/sample" "$C/sample" || fail "копия"
sed 's/^\( *\)slug=slug or default_slug()  # which project/\1slug=default_slug()/' roomplan/demo.py > "$C/roomplan/demo.py"
cmp -s roomplan/demo.py "$C/roomplan/demo.py" && fail "мутация ничего не изменила"
(cd "$C" && PYTHONPATH=tests $PYTEST tests/test_multi_demo.py) > "$TMP/mut.log" 2>&1; rc=$?
[ $rc -eq 1 ] || { tail -20 "$TMP/mut.log"; fail "мутация: код $rc, ожидался 1"; }
grep -qE '^E .*wrong project for slug' "$TMP/mut.log" || { tail -20 "$TMP/mut.log"; fail "мутация красная не из-за выдачи по slug"; }
echo "ok мутация: $(grep -E '^E .*wrong project for slug' "$TMP/mut.log" | head -1 | cut -c1-120)"
echo "== (в) Chrome: переключатель"
build(){  # slug-dir, name, video
  mkdir -p "$TMP/$1"
  python tools/build_demo_project.py --result sample/result.json --cad sample/real_cad_881309 --video "$3" --source-url "https://real.host/$1" --name "$2" --out "$TMP/$1/p.zip" > /dev/null || fail "сборка $1"
}
mkdir -p "$TMP/v2"
PYTHONPATH=tests python -c "import sys;from test_demo_project import fake_mp4;fake_mp4(sys.argv[1],seconds=9.)" "$TMP/v2/second.mp4" || fail "второе видео"
build first "Квартира Первая" sample/video_ls1280_fps30.mp4
build second "Квартира Вторая" "$TMP/v2/second.mp4"
D1=$TMP/two; D2=$TMP/one
ROOMPLAN_DATA_DIR=$D1 sh tools/install_demo.sh "$TMP/first/p.zip" sample/video_ls1280_fps30.mp4 first > /dev/null || fail "установка first"
ROOMPLAN_DATA_DIR=$D1 sh tools/install_demo.sh "$TMP/second/p.zip" "$TMP/v2/second.mp4" second > /dev/null || fail "установка second"
ROOMPLAN_DATA_DIR=$D2 sh tools/install_demo.sh "$TMP/first/p.zip" sample/video_ls1280_fps30.mp4 first > /dev/null || fail "установка одного"
free_port(){ python -c "import socket;s=socket.socket();s.bind(('127.0.0.1',0));print(s.getsockname()[1]);s.close()"; }
P1=$(free_port); P2=$(free_port)
ROOMPLAN_DATA_DIR=$D1 python server.py --port "$P1" > "$TMP/s1.log" 2>&1 &
SERVERS="$SERVERS $!"
ROOMPLAN_DATA_DIR=$D2 python server.py --port "$P2" > "$TMP/s2.log" 2>&1 &
SERVERS="$SERVERS $!"
for p in "$P1" "$P2"; do
  n=0; until curl -s --noproxy '*' -o /dev/null "http://127.0.0.1:$p/api/health"; do n=$((n+1)); [ $n -gt 30 ] && fail "сервер $p не поднялся"; sleep 1; done
done
PATH=$OLD_PATH ${UI_PYTHON:-/usr/bin/python3} tests/demo_multi_ui.py "http://127.0.0.1:$P1/" "http://127.0.0.1:$P2/" ${DEMO_UI_SHOT:-} || fail "UI"
echo "ORACLE OK"
