#!/bin/sh
# Oracle: the branded interface — the name Roometrica, the pair «roometrica | AIRI 5 лет» in the header, the AIJ 2026
# palette and Inter, the library closed by default (web/index.html, web/style.css, web/app.js, web/brand, web/fonts).
#  (а) no visible «RoomPlan» is left in the pages and in the names of downloaded files
#  (б) Chrome: tests/brand_ui.py on the demo creek-beach-q; shots for the eyes -> $RPCAM_OUT/brand/*.png
#  (в) mutation: web/ of b59e5b3 (before the branding) with the new test -> (б) red
# Writes only into a temporary directory and $RPCAM_OUT/brand. Needs RES_IN/creek-beach-q.zip and HOME_RO/videos/2pPWHjMF8kU.mp4 (x4).
set -u
cd "$(dirname "$0")/.." || exit 2
TMP=$(mktemp -d) || exit 2
SERVER=
trap '[ -n "$SERVER" ] && kill "$SERVER" 2>/dev/null; rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1 NODE_NO_WARNINGS=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
fail(){ echo "ORACLE FAIL: $*"; exit 1; }
BASE=b59e5b3
OUT=${RPCAM_OUT:-../wall_out}; SHOTS=$OUT/brand
DATA=${HOME_RO:-/home/jovyan/users/bulat/rp_phaseB/demo_20261110}
ZIP=${RES_IN:-../res_in}/creek-beach-q.zip; VIDEO=$DATA/videos/2pPWHjMF8kU.mp4; SLUG=creek-beach-q
UI_PY=${UI_PYTHON:-/usr/bin/python3}
ROOT=$(pwd)
echo "== код $(git rev-parse --short HEAD 2>/dev/null || echo "${RPCAM_SHA:-?}")"
git cat-file -e "$BASE^{commit}" 2>/dev/null || fail "нет коммита $BASE"
[ -f "$ZIP" ] && [ -f "$VIDEO" ] || fail "нет демо-проекта $ZIP или видео $VIDEO"

echo "== (а) видимое имя"
# technical identifiers stay: the python package roomplan, ROOMPLAN_* variables, window.roomPlan, the service name roomplan-app
LEFT=$(grep -n -o -i -E "<title>[^<]*roomplan[^<]*|document\.title=[^;]*roomplan[^;]*|'roomplan-[^']*\.(zip|svg|png|webm)'|>room<span>plan" web/*.html web/app.js server.py)
[ -z "$LEFT" ] || fail "осталось видимое RoomPlan: $LEFT"
for f in web/brand/airi-5-white.svg web/fonts/Inter-Regular.woff2 web/fonts/Inter-Medium.woff2 web/fonts/Inter-SemiBold.woff2 web/fonts/LICENSE.txt; do [ -s "$f" ] || fail "нет $f"; done
echo "ok заголовки, шапки и имена скачиваемых файлов — Roometrica; логотип и Inter лежат в web/"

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

echo "== (б) Chrome: имя, логотип, шрифт, палитра, библиотека на $SLUG"
mkdir -p "$TMP/shots"
serve "$ROOT" new
$UI_PY tests/brand_ui.py "$URL" "$SLUG" "$TMP/shots" > "$TMP/ui.log" 2>&1; rc=$?
stop
grep '^ok' "$TMP/ui.log" | sed 's/^/   /'
[ $rc -eq 0 ] && tail -1 "$TMP/ui.log" | grep -qx 'BRAND UI OK' || { tail -15 "$TMP/ui.log"; fail "tests/brand_ui.py"; }
echo "ok tests/brand_ui.py: BRAND UI OK"

echo "== (в) мутация: web/ коммита $BASE (до оформления) -> (б) красный"
M=$TMP/mut; mkdir -p "$M"
git archive "$BASE" | tar -x -C "$M" || fail "git archive $BASE"
mkdir -p "$M/tests" && cp tests/brand_ui.py "$M/tests/"
serve "$M" mut
$UI_PY "$M/tests/brand_ui.py" "$URL" "$SLUG" > "$TMP/mui.log" 2>&1 && { stop; fail "мутация: (б) зелёный"; }
stop
echo "ok мутация красная: $(grep -m1 'BRAND UI FAIL' "$TMP/mui.log" | cut -c1-160)"

rm -rf "$SHOTS" && mkdir -p "$SHOTS" && cp "$TMP"/shots/*.png "$SHOTS"/ && echo "ok снимки: $(cd "$SHOTS" && ls *.png | tr '\n' ' ')"
echo "ORACLE OK"
