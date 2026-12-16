#!/bin/sh
# Oracle: the layout of the editor (Bulat 17.11) — the library open and the inspector closed by default («Параметры»), the video a column
# of the layout between the scene and the inspector (never over the scene, «Свернуть» / «Видео»), «Дверь» and «Окно» in the library,
# the replay landing in the video column (web/index.html, web/style.css, web/app.js, web/replay.js).
#  (б) Chrome: tests/layout_ui.py on the demo creek-beach-q (Л1–Л6); shots for the eyes -> $RPCAM_OUT/layout/*.png
#  (в) мутация: web/ of dfa0fba (before the layout) with the new test -> (б) red; then each changed web file alone at dfa0fba -> red
# Writes only into a temporary directory and $RPCAM_OUT/layout. Needs RES_IN/creek-beach-q.zip and HOME_RO/videos/2pPWHjMF8kU.mp4 (x4).
set -u
cd "$(dirname "$0")/.." || exit 2
TMP=$(mktemp -d) || exit 2
SERVER=
trap '[ -n "$SERVER" ] && kill "$SERVER" 2>/dev/null; rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1 NODE_NO_WARNINGS=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
fail(){ echo "ORACLE FAIL: $*"; exit 1; }
BASE=dfa0fba
OUT=${RPCAM_OUT:-../wall_out}; SHOTS=$OUT/layout
DATA=${HOME_RO:-/home/jovyan/users/bulat/rp_phaseB/demo_20261110}
ZIP=${RES_IN:-../res_in}/creek-beach-q.zip; VIDEO=$DATA/videos/2pPWHjMF8kU.mp4; SLUG=creek-beach-q
UI_PY=${UI_PYTHON:-/usr/bin/python3}
ROOT=$(pwd)
echo "== код $(git rev-parse --short HEAD 2>/dev/null || echo "${RPCAM_SHA:-?}")"
git cat-file -e "$BASE^{commit}" 2>/dev/null || fail "нет коммита $BASE"
[ -f "$ZIP" ] && [ -f "$VIDEO" ] || fail "нет демо-проекта $ZIP или видео $VIDEO"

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

echo "== (б) Chrome: раскладка на $SLUG (Л1–Л6)"
mkdir -p "$TMP/shots"
serve "$ROOT" new
$UI_PY tests/layout_ui.py "$URL" "$SLUG" "$TMP/shots" > "$TMP/ui.log" 2>&1; rc=$?
stop
grep '^ok' "$TMP/ui.log" | sed 's/^/   /'
[ $rc -eq 0 ] && tail -1 "$TMP/ui.log" | grep -qx 'LAYOUT UI OK' || { tail -15 "$TMP/ui.log"; fail "tests/layout_ui.py"; }
echo "ok tests/layout_ui.py: LAYOUT UI OK"

echo "== (г) Chrome: правки редактора 17.11 13:05–13:40 (Э1–Э6), tests/editor_ui.py"
serve "$ROOT" editor
$UI_PY tests/editor_ui.py "$URL" "$SLUG" > "$TMP/ed.log" 2>&1; rc=$?
stop
grep '^ok' "$TMP/ed.log" | sed 's/^/   /'
[ $rc -eq 0 ] && tail -1 "$TMP/ed.log" | grep -qx 'EDITOR UI OK' || { tail -15 "$TMP/ed.log"; fail "tests/editor_ui.py"; }
echo "ok tests/editor_ui.py: EDITOR UI OK"
echo "== (г) мутация: web/ коммита b82aee6 (до правок редактора) -> красный по каждому из Э1–Э7"
ME=$TMP/mute; mkdir -p "$ME"; git archive HEAD | tar -x -C "$ME" && rm -rf "$ME/web" && git archive b82aee6 web | tar -x -C "$ME" || fail "git archive b82aee6"
serve "$ME" mute
EDITOR_COLLECT=1 $UI_PY "$ME/tests/editor_ui.py" "$URL" "$SLUG" > "$TMP/med.log" 2>&1 && { stop; fail "мутация b82aee6: editor_ui зелёный"; }
stop
for e in Э1 Э2 Э3 Э4 Э5 Э6 Э7; do grep -q "^EDITOR UI FAIL: $e" "$TMP/med.log" || { tail -12 "$TMP/med.log"; fail "мутация b82aee6: $e не красный"; }; done
echo "ok мутация b82aee6 красная по Э1–Э7: $(grep '^EDITOR UI FAIL: Э' "$TMP/med.log" | cut -c18-60 | tr '\n' ' ')"
echo "== (г) мутация: web/ коммита cdc2bad (откат переноса терял высоту потолка) -> Э2 красный"
MC=$TMP/mutc; mkdir -p "$MC"; git archive HEAD | tar -x -C "$MC" && rm -rf "$MC/web" && git archive cdc2bad web | tar -x -C "$MC" || fail "git archive cdc2bad"
serve "$MC" mutc
EDITOR_COLLECT=1 $UI_PY "$MC/tests/editor_ui.py" "$URL" "$SLUG" > "$TMP/mcd.log" 2>&1 && { stop; fail "мутация cdc2bad: editor_ui зелёный"; }
stop
grep -q '^EDITOR UI FAIL: Э2.*потолок' "$TMP/mcd.log" || { tail -12 "$TMP/mcd.log"; fail "мутация cdc2bad: Э2 не красный на высоте потолка"; }
echo "ok мутация cdc2bad красная на Э2 (откат и высота потолка): $(grep -m1 -o 'откат: потолок [^,]*' "$TMP/mcd.log")"
echo "== (г) мутация: web/ коммита c16f1f4 (отпускание шло в инструмент пола при любом жесте) -> Э7 защита красная"
MF=$TMP/mutf; mkdir -p "$MF"; git archive HEAD | tar -x -C "$MF" && rm -rf "$MF/web" && git archive c16f1f4 web | tar -x -C "$MF" || fail "git archive c16f1f4"
serve "$MF" mutf
EDITOR_COLLECT=1 $UI_PY "$MF/tests/editor_ui.py" "$URL" "$SLUG" > "$TMP/mfd.log" 2>&1 && { stop; fail "мутация c16f1f4: editor_ui зелёный"; }
stop
grep -q '^EDITOR UI FAIL: Э7 защита' "$TMP/mfd.log" || { tail -12 "$TMP/mfd.log"; fail "мутация c16f1f4: защита Э7 не красная"; }
echo "ok мутация c16f1f4 красная на защите Э7: $(grep -m1 '^EDITOR UI FAIL: Э7 защита' "$TMP/mfd.log" | cut -c18-170)"

echo "== (в) мутация: web/ коммита $BASE (до раскладки) с новым тестом -> (б) красный"
M=$TMP/mut; mkdir -p "$M"
git archive HEAD | tar -x -C "$M" && rm -rf "$M/web" && git archive "$BASE" web | tar -x -C "$M" || fail "git archive"
mkdir -p "$M/tests" && cp tests/layout_ui.py "$M/tests/"
serve "$M" mut
$UI_PY "$M/tests/layout_ui.py" "$URL" "$SLUG" > "$TMP/mui.log" 2>&1 && { stop; fail "мутация: (б) зелёный"; }
stop
echo "ok мутация красная: $(grep -m1 'LAYOUT UI FAIL' "$TMP/mui.log" | cut -c1-160)"
# the owner's remarks of 17.11 ≈11:35 (Л7): web/ of 13f2347 (the layout before them) -> red on Л7
M7=$TMP/mut7; mkdir -p "$M7"; git archive HEAD | tar -x -C "$M7" && rm -rf "$M7/web" && git archive 13f2347 web | tar -x -C "$M7" || fail "git archive 13f2347"
serve "$M7" mut7
$UI_PY "$M7/tests/layout_ui.py" "$URL" "$SLUG" > "$TMP/m7.log" 2>&1 && { stop; fail "мутация 13f2347: (б) зелёный"; }
stop
grep -q 'LAYOUT UI FAIL: Л7' "$TMP/m7.log" || { tail -8 "$TMP/m7.log"; fail "мутация 13f2347: красный не на Л7"; }
echo "ok мутация 13f2347 (до замечаний 17.11) красная на Л7: $(grep -m1 'LAYOUT UI FAIL' "$TMP/m7.log" | cut -c1-170)"
for f in web/index.html web/style.css web/app.js web/replay.js; do  # each changed file alone back at $BASE (the rest HEAD)
  M1=$TMP/mut1; rm -rf "$M1"; mkdir -p "$M1"; git archive HEAD | tar -x -C "$M1" || fail "git archive HEAD"
  git show "$BASE:$f" > "$M1/$f" || fail "git show $BASE:$f"
  serve "$M1" "m1_$(basename "$f")"
  $UI_PY "$M1/tests/layout_ui.py" "$URL" "$SLUG" > "$TMP/m1.log" 2>&1 && { stop; fail "мутация $f: (б) зелёный"; }
  stop
  echo "ok мутация $f красная: $(grep -m1 -E 'LAYOUT UI FAIL|Error' "$TMP/m1.log" | cut -c1-170)"
done

rm -rf "$SHOTS" && mkdir -p "$SHOTS" && cp "$TMP"/shots/*.png "$SHOTS"/ && echo "ok снимки: $(cd "$SHOTS" && ls *.png | tr '\n' ' ')"
echo "ORACLE OK"
