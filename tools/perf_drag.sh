#!/bin/sh
# Measure (not an oracle): the lag of selecting and dragging an object (Bulat 17.11), HEAD and web/ of b82aee6 (before the editor fixes of
# 17.11) on the same machine: tests/perf_drag.py prints the handler and frame times. Writes only into a temporary directory.
set -u
cd "$(dirname "$0")/.." || exit 2
TMP=$(mktemp -d) || exit 2
SERVER=
trap '[ -n "$SERVER" ] && kill "$SERVER" 2>/dev/null; rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1 NODE_NO_WARNINGS=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
fail(){ echo "ORACLE FAIL: $*"; exit 1; }
BASE=b82aee6
OUT=${RPCAM_OUT:-../wall_out}; SHOTS=$OUT/perf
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

echo "== HEAD"
serve "$ROOT" new
$UI_PY tests/perf_drag.py "$URL" "$SLUG" HEAD 2>&1 | tail -3; stop
echo "== web/ $BASE"
M=$TMP/base; mkdir -p "$M"; git archive HEAD | tar -x -C "$M" && rm -rf "$M/web" && git archive "$BASE" web | tar -x -C "$M" || fail "git archive"
serve "$M" base
$UI_PY "$M/tests/perf_drag.py" "$URL" "$SLUG" "$BASE" 2>&1 | tail -3; stop
echo "PERF DONE"
