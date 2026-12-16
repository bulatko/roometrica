#!/bin/sh
# Oracle: «повтор обработки» on opening a project built from a video (web/replay.js, web/scene.js replay interface, web/app.js,
# web/index.html, web/style.css): three acts «Видео → 3D-информация → План» on the project's data, ending in the state of a usual opening.
#  (а) node tests/test_replay.mjs: times of appearance of the points on creek-beach-q and on a synthetic track, the acts, RoomScene's replay interface
#  (б) Chrome: tests/replay_ui.py on the demo creek-beach-q (Б1–Б11); shots for the eyes -> $RPCAM_OUT/replay/*.png
#  (в) мутация: web/ of fa0f71b (before the replay) with the new tests -> (а) and (б) red; then each of the five changed web files
#      alone back at fa0f71b (the rest HEAD) -> (б) red
# Writes only into a temporary directory and $RPCAM_OUT/replay. Needs RES_IN/creek-beach-q.zip and HOME_RO/videos/2pPWHjMF8kU.mp4 (x4).
set -u
cd "$(dirname "$0")/.." || exit 2
TMP=$(mktemp -d) || exit 2
SERVER=
trap '[ -n "$SERVER" ] && kill "$SERVER" 2>/dev/null; rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1 NODE_NO_WARNINGS=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
fail(){ echo "ORACLE FAIL: $*"; exit 1; }
BASE=fa0f71b
OUT=${RPCAM_OUT:-../wall_out}; SHOTS=$OUT/replay
DATA=${HOME_RO:-/home/jovyan/users/bulat/rp_phaseB/demo_20261110}
ZIP=${RES_IN:-../res_in}/creek-beach-q.zip; VIDEO=$DATA/videos/2pPWHjMF8kU.mp4; SLUG=creek-beach-q
UI_PY=${UI_PYTHON:-/usr/bin/python3}
ROOT=$(pwd)
echo "== код $(git rev-parse --short HEAD 2>/dev/null || echo "${RPCAM_SHA:-?}")"
git cat-file -e "$BASE^{commit}" 2>/dev/null || fail "нет коммита $BASE"
[ -f "$ZIP" ] && [ -f "$VIDEO" ] || fail "нет демо-проекта $ZIP или видео $VIDEO"
ZIP=$(cd "$(dirname "$ZIP")" && pwd)/$(basename "$ZIP")

echo "== (а) node: времена появления точек, акты, интерфейс повтора RoomScene"
node tests/test_replay.mjs "$ZIP" > "$TMP/a.log" 2>&1 || { tail -20 "$TMP/a.log"; fail "tests/test_replay.mjs"; }
grep '^ok' "$TMP/a.log" | sed 's/^/   /'
tail -1 "$TMP/a.log" | grep -qx 'REPLAY MATH OK' || fail "tests/test_replay.mjs: нет REPLAY MATH OK"
echo "ok tests/test_replay.mjs: REPLAY MATH OK"

UV_CACHE_DIR=${UV_CACHE_DIR:-$HOME/.cache/uv} uv venv -q --python 3.12 "$TMP/v" || fail "uv venv"
uv pip install -q --python "$TMP/v/bin/python" -r requirements.txt numpy || fail "uv pip"
PY=$TMP/v/bin/python
free_port(){ $PY -c "import socket;s=socket.socket();s.bind(('127.0.0.1',0));print(s.getsockname()[1]);s.close()"; }
serve(){  # app root, tag -> SERVER, URL
  D=$TMP/data_$2
  ( cd "$1" && ROOMPLAN_DATA_DIR=$D sh tools/install_demo.sh "$ZIP" "$VIDEO" "$SLUG" ) > "$TMP/inst.log" 2>&1 || { cat "$TMP/inst.log"; fail "установка $2"; }
  P=$(free_port)
  ( cd "$1" && ROOMPLAN_DATA_DIR=$D exec $PY server.py --port "$P" ) > "$TMP/s_$2.log" 2>&1 &
  SERVER=$!
  n=0; until curl -s --noproxy '*' -o /dev/null "http://127.0.0.1:$P/api/health"; do n=$((n+1)); [ $n -gt 60 ] && fail "сервер $2 не поднялся"; sleep 1; done
  URL=http://127.0.0.1:$P/
}
stop(){ kill "$SERVER" 2>/dev/null; wait "$SERVER" 2>/dev/null; SERVER=; }

echo "== (в0) мутация: web/ коммита 13f2347 (до замечаний 17.11 ≈11:35) с новыми тестами -> красный по каждому из Б16, Б17, Б18"
M0=$TMP/mut0; mkdir -p "$M0"; git archive HEAD | tar -x -C "$M0" && rm -rf "$M0/web" && git archive 13f2347 web | tar -x -C "$M0" || fail "git archive 13f2347"
serve "$M0" mut0
REPLAY_COLLECT=1 $UI_PY "$M0/tests/replay_ui.py" "$URL" "$SLUG" > "$TMP/m0.log" 2>&1 && { stop; fail "мутация 13f2347: (б) зелёный"; }
stop
for b in Б16 Б17 Б18; do grep -q "^REPLAY UI FAIL: $b" "$TMP/m0.log" || { tail -12 "$TMP/m0.log"; fail "мутация 13f2347: $b не красный"; }; done
echo "ok мутация 13f2347 красная по Б16, Б17, Б18: $(grep '^REPLAY UI FAIL: Б1[678]' "$TMP/m0.log" | cut -c17-80 | tr '\n' ' ')"

echo "== (б) Chrome: повтор на $SLUG (Б1–Б21)"
mkdir -p "$TMP/shots"
serve "$ROOT" new
$UI_PY tests/replay_ui.py "$URL" "$SLUG" "$TMP/shots" > "$TMP/ui.log" 2>&1; rc=$?
stop
grep '^ok' "$TMP/ui.log" | sed 's/^/   /'
[ $rc -eq 0 ] && tail -1 "$TMP/ui.log" | grep -qx 'REPLAY UI OK' || { tail -15 "$TMP/ui.log"; fail "tests/replay_ui.py"; }
echo "ok tests/replay_ui.py: REPLAY UI OK"

echo "== (в) мутация: web/ коммита $BASE (до повтора) с новыми тестами -> (а) и (б) красные"
M=$TMP/mut; mkdir -p "$M"
git archive "$BASE" | tar -x -C "$M" || fail "git archive $BASE"
mkdir -p "$M/tests" && cp tests/test_replay.mjs tests/replay_ui.py "$M/tests/"
( cd "$M" && node tests/test_replay.mjs "$ZIP" ) > "$TMP/ma.log" 2>&1 && fail "мутация: (а) зелёный"
echo "ok мутация (а) красная: $(grep -m1 -E 'Error|assert' "$TMP/ma.log" | cut -c1-160)"
serve "$M" mut
$UI_PY "$M/tests/replay_ui.py" "$URL" "$SLUG" > "$TMP/mui.log" 2>&1 && { stop; fail "мутация: (б) зелёный"; }
stop
echo "ok мутация (б) красная: $(grep -m1 'REPLAY UI FAIL' "$TMP/mui.log" | cut -c1-160)"
for f in web/replay.js web/scene.js web/app.js web/index.html web/style.css; do
  M1=$TMP/mut1; rm -rf "$M1"; mkdir -p "$M1"
  git archive HEAD | tar -x -C "$M1" || fail "git archive HEAD"
  if git cat-file -e "$BASE:$f" 2>/dev/null; then git show "$BASE:$f" > "$M1/$f"; else rm -f "$M1/$f"; fi
  serve "$M1" "m1_$(basename "$f")"
  $UI_PY "$M1/tests/replay_ui.py" "$URL" "$SLUG" > "$TMP/m1.log" 2>&1 && { stop; fail "мутация $f: (б) зелёный"; }
  stop
  echo "ok мутация $f красная: $(grep -m1 -E 'REPLAY UI FAIL|Error' "$TMP/m1.log" | cut -c1-170)"
done

rm -rf "$SHOTS" && mkdir -p "$SHOTS" && cp "$TMP"/shots/*.png "$SHOTS"/ && echo "ok снимки: $(cd "$SHOTS" && ls *.png | tr '\n' ' ')"
echo "ORACLE OK"
